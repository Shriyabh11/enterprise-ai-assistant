"""LangGraph orchestration: Supervisor -> Specialist -> Tools (with human approval interrupt/resume).

Every model call and every tool call passes through ``HarnessRuntime``.
Checkpointing uses ``AsyncSqliteSaver`` (or any ``BaseCheckpointSaver``) keyed by
``tenant_id:conversation_id``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from enterprise_assistant.agents.local_tools import CALCULATOR_TOOL
from enterprise_assistant.agents.profiles import DELEGATE_TOOL, SPECIALISTS
from enterprise_assistant.agents.prompts import SUPERVISOR_PROMPT
from enterprise_assistant.approvals.service import ApprovalService
from enterprise_assistant.config.settings import Settings
from enterprise_assistant.domain.entities import MemoryItem
from enterprise_assistant.domain.tools import ToolCall, ToolSpec
from enterprise_assistant.guardrails.policies import ToolPolicy
from enterprise_assistant.guardrails.tool_risk import classify_tool
from enterprise_assistant.harness.context_manager import ContextBuilder
from enterprise_assistant.harness.events import EventType, ExecutionEvent
from enterprise_assistant.harness.runtime import HarnessRuntime
from enterprise_assistant.harness.types import ModelRequest, RunContext, ToolRequest
from enterprise_assistant.mcp.registry import ToolRegistry
from enterprise_assistant.orchestration.routing import (
    route_after_specialist_model,
    route_after_supervisor,
    route_after_tools,
)
from enterprise_assistant.orchestration.state import AssistantState
from enterprise_assistant.security.tool_gate import business_args


@dataclass
class ActiveRun:
    run: RunContext
    memories: list[MemoryItem]


class Orchestrator:
    def __init__(
        self,
        *,
        settings: Settings,
        runtime: HarnessRuntime,
        registry: ToolRegistry,
        approvals: ApprovalService,
        policy: ToolPolicy,
        checkpointer: BaseCheckpointSaver,
    ) -> None:
        self._settings = settings
        self._runtime = runtime
        self._registry = registry
        self._approvals = approvals
        self._policy = policy
        self._context_builder = ContextBuilder()
        self._active_runs: dict[str, ActiveRun] = {}
        self.graph = self._build_graph(checkpointer)

    def register_run(self, run: RunContext, memories: list[MemoryItem]) -> None:
        self._active_runs[run.run_id] = ActiveRun(run=run, memories=memories)

    def unregister_run(self, run_id: str) -> None:
        self._active_runs.pop(run_id, None)

    def _get_run(self, config: RunnableConfig) -> ActiveRun:
        run_id = config.get("configurable", {}).get("run_id", "")
        active = self._active_runs.get(run_id)
        if active is None:
            raise RuntimeError(f"missing active run context for run_id={run_id!r}")
        return active

    def _specialist_tools(self, agent_name: str) -> list[ToolSpec]:
        profile = SPECIALISTS[agent_name]
        tools = list(self._registry.for_agent(profile.allowed_tools))
        if CALCULATOR_TOOL.name in profile.allowed_tools:
            tools.append(CALCULATOR_TOOL)
        return tools

    def _build_graph(self, checkpointer: BaseCheckpointSaver) -> Any:
        builder = StateGraph(AssistantState)

        async def supervisor_node(state: AssistantState, config: RunnableConfig) -> dict[str, Any]:
            active = self._get_run(config)
            run = active.run.for_agent("supervisor")
            iterations = state.get("supervisor_iterations", 0)
            if iterations >= self._settings.max_supervisor_iterations:
                answer = "I reached the maximum delegation limit for this turn. Here is what I gathered so far."
                return {
                    "messages": [AIMessage(content=answer)],
                    "active_agent": "",
                    "active_call_id": "",
                    "active_task": "",
                    "final_answer": answer,
                }

            sys_msg = self._context_builder.build_system_prompt(
                SUPERVISOR_PROMPT, run.ctx, active.memories
            )
            resp = await self._runtime.call_model(
                ModelRequest(
                    run=run,
                    messages=[sys_msg, *state["messages"]],
                    tools=[DELEGATE_TOOL],
                )
            )
            msg = resp.message
            if msg.tool_calls:
                call = msg.tool_calls[0]
                if call["name"] == "delegate_to":
                    target = str(call["args"].get("agent", "")).strip().lower()
                    task = str(call["args"].get("task", "")).strip()
                    if target in SPECIALISTS:
                        run.sink.emit(
                            ExecutionEvent(
                                type=EventType.AGENT_STEP,
                                run_id=run.run_id,
                                request_id=run.ctx.request_id,
                                tenant_id=run.ctx.tenant_id,
                                user_id=run.ctx.user_id,
                                agent="supervisor",
                                name=f"delegate:{target}",
                                attributes={"task": task[:120]},
                            )
                        )
                        return {
                            "messages": [msg],
                            "specialist_messages": [HumanMessage(content=task)],
                            "active_agent": target,
                            "active_call_id": call["id"],
                            "active_task": task,
                            "supervisor_iterations": iterations + 1,
                            "specialist_steps": 0,
                        }
            text = msg.content if isinstance(msg.content, str) else str(msg.content)
            return {
                "messages": [msg],
                "active_agent": "",
                "active_call_id": "",
                "active_task": "",
                "final_answer": text,
            }

        async def specialist_model_node(state: AssistantState, config: RunnableConfig) -> dict[str, Any]:
            active = self._get_run(config)
            agent_name = state["active_agent"]
            profile = SPECIALISTS[agent_name]
            run = active.run.for_agent(agent_name)
            sys_msg = self._context_builder.build_system_prompt(profile.prompt, run.ctx)
            tools = self._specialist_tools(agent_name)

            resp = await self._runtime.call_model(
                ModelRequest(
                    run=run,
                    messages=[sys_msg, *state["specialist_messages"]],
                    tools=tools,
                )
            )
            msg = resp.message
            if msg.tool_calls:
                return {
                    "specialist_messages": [*state["specialist_messages"], msg],
                    "specialist_steps": state.get("specialist_steps", 0) + 1,
                }
            answer = msg.content if isinstance(msg.content, str) else str(msg.content)
            return {
                "messages": [ToolMessage(content=answer, tool_call_id=state["active_call_id"], name="delegate_to")],
                "specialist_messages": [],
                "active_agent": "",
                "active_call_id": "",
                "active_task": "",
            }

        async def execute_tools_node(state: AssistantState, config: RunnableConfig) -> dict[str, Any]:
            active = self._get_run(config)
            agent_name = state["active_agent"]
            profile = SPECIALISTS[agent_name]
            run = active.run.for_agent(agent_name)
            tools_by_name = {t.name: t for t in self._specialist_tools(agent_name)}
            last_msg = state["specialist_messages"][-1]
            tool_calls = getattr(last_msg, "tool_calls", [])
            new_messages: list[ToolMessage] = []
            citations = list(state.get("citations", []))

            for raw_call in tool_calls:
                name = raw_call["name"]
                call_id = raw_call["id"]
                raw_args = dict(raw_call.get("args") or {})
                spec = tools_by_name.get(name)
                if spec is None:
                    new_messages.append(
                        ToolMessage(
                            content=f"BLOCKED: tool {name!r} is not available to {agent_name}.",
                            tool_call_id=call_id,
                            name=name,
                        )
                    )
                    continue

                assessment = classify_tool(self._policy, name, raw_args)
                approval_token: str | None = None
                exec_args = business_args(raw_args)

                if assessment.requires_approval:
                    req = await self._approvals.create_or_get_pending(
                        run.ctx,
                        conversation_id=run.conversation_id,
                        tool_call_id=call_id,
                        tool_name=name,
                        proposed_args=exec_args,
                    )
                    decision = interrupt(
                        {
                            "approval_id": req.id,
                            "tool_name": name,
                            "proposed_args": req.proposed_args,
                            "risk": assessment.risk.value,
                            "conversation_id": run.conversation_id,
                        }
                    )
                    action = str((decision or {}).get("action", "reject"))
                    if action == "reject":
                        reason = str((decision or {}).get("reason", "rejected by user"))
                        new_messages.append(
                            ToolMessage(
                                content=f"REJECTED: {name} was rejected ({reason}).",
                                tool_call_id=call_id,
                                name=name,
                            )
                        )
                        continue
                    approval_token = str((decision or {}).get("approval_token", ""))
                    if isinstance((decision or {}).get("final_args"), dict):
                        exec_args = business_args(decision["final_args"])

                result = await self._runtime.call_tool(
                    ToolRequest(
                        run=run,
                        call=ToolCall(id=call_id, name=name, args=exec_args),
                        tool=spec,
                        allowed_tools=profile.allowed_tools,
                        approval_token=approval_token,
                    )
                )
                if name == "search_internal_docs" and not result.is_error:
                    try:
                        parsed = json.loads(result.content)
                        for item in parsed.get("results", []):
                            citations.append(item)
                    except ValueError:
                        pass
                new_messages.append(ToolMessage(content=result.content, tool_call_id=call_id, name=name))

            return {
                "specialist_messages": [*state["specialist_messages"], *new_messages],
                "citations": citations,
            }

        async def specialist_finalize_node(state: AssistantState, _config: RunnableConfig) -> dict[str, Any]:
            last = state["specialist_messages"][-1] if state["specialist_messages"] else None
            content = last.content if isinstance(last, ToolMessage) else "Specialist step limit reached."
            return {
                "messages": [
                    ToolMessage(content=str(content), tool_call_id=state["active_call_id"], name="delegate_to")
                ],
                "specialist_messages": [],
                "active_agent": "",
                "active_call_id": "",
                "active_task": "",
            }

        builder.add_node("supervisor", supervisor_node)
        builder.add_node("specialist_model", specialist_model_node)
        builder.add_node("execute_tools", execute_tools_node)
        builder.add_node("specialist_finalize", specialist_finalize_node)

        builder.add_edge(START, "supervisor")
        builder.add_conditional_edges(
            "supervisor",
            route_after_supervisor,
            {"specialist_model": "specialist_model", "end": END},
        )
        builder.add_conditional_edges(
            "specialist_model",
            route_after_specialist_model,
            {"execute_tools": "execute_tools", "supervisor": "supervisor"},
        )
        builder.add_conditional_edges(
            "execute_tools",
            lambda s: route_after_tools(s, self._settings.max_specialist_steps),
            {"specialist_model": "specialist_model", "specialist_finalize": "specialist_finalize"},
        )
        builder.add_edge("specialist_finalize", "supervisor")

        return builder.compile(checkpointer=checkpointer)
