"""Chat service: orchestrates input guard -> memory -> LangGraph -> output guard -> persistence.

Handles both initial turns and resuming an interrupted turn after human approval.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from enterprise_assistant.application.services.conversation_service import ConversationService
from enterprise_assistant.application.services.memory_service import MemoryService
from enterprise_assistant.approvals.models import ApprovalAction
from enterprise_assistant.approvals.service import ApprovalService
from enterprise_assistant.config.settings import Settings
from enterprise_assistant.domain.entities import (
    AuditEvent,
    MessageRole,
    TenantContext,
    new_id,
)
from enterprise_assistant.domain.exceptions import BudgetExceeded, HarnessError
from enterprise_assistant.domain.interfaces import AuditRepository
from enterprise_assistant.guardrails.input_guard import InputGuard, Verdict
from enterprise_assistant.guardrails.output_guard import OutputGuard
from enterprise_assistant.harness.events import EventSink, EventType, ExecutionEvent
from enterprise_assistant.harness.execution_budget import RunBudget
from enterprise_assistant.harness.types import RunContext
from enterprise_assistant.knowledge.citations import Citation
from enterprise_assistant.orchestration.graph import Orchestrator
from enterprise_assistant.security.tenant_context import thread_id

log = logging.getLogger(__name__)
_REMEMBER = re.compile(r"^\s*(?:please\s+)?(?:remember|note)\s+(?:that\s+)?(.+)$", re.I)


@dataclass
class PendingApprovalInfo:
    approval_id: str
    tool_name: str
    proposed_args: dict[str, Any]
    risk: str


@dataclass
class ChatResult:
    conversation_id: str
    run_id: str
    status: str  # completed | waiting_approval | blocked | escalated | error
    answer: str
    citations: list[Citation] = field(default_factory=list)
    pending_approval: PendingApprovalInfo | None = None
    budget: dict[str, float | int] = field(default_factory=dict)


class ChatService:
    def __init__(
        self,
        *,
        settings: Settings,
        orchestrator: Orchestrator,
        conversations: ConversationService,
        memory: MemoryService,
        approvals: ApprovalService,
        audit: AuditRepository,
        input_guard: InputGuard,
        output_guard: OutputGuard,
        sink: EventSink,
    ) -> None:
        self._settings = settings
        self._orch = orchestrator
        self._convs = conversations
        self._memory = memory
        self._approvals = approvals
        self._audit = audit
        self._in_guard = input_guard
        self._out_guard = output_guard
        self._sink = sink

    async def send_message(
        self, ctx: TenantContext, message: str, *, conversation_id: str | None = None
    ) -> ChatResult:
        conv = await self._convs.get_or_create(ctx, conversation_id)
        run_id = new_id("run_")

        guard = await self._in_guard.check(message)
        if guard.verdict != Verdict.ALLOW:
            status = "blocked" if guard.verdict == Verdict.BLOCK else "escalated"
            self._sink.emit(
                ExecutionEvent(
                    type=EventType.GUARDRAIL, run_id=run_id, request_id=ctx.request_id,
                    tenant_id=ctx.tenant_id, user_id=ctx.user_id, name="input_guard",
                    status="blocked", attributes={"verdict": guard.verdict.value, "reasons": guard.reasons},
                )
            )
            await self._audit.record(
                AuditEvent(
                    tenant_id=ctx.tenant_id, user_id=ctx.user_id, action=f"guardrail.input.{status}",
                    resource_type="conversation", resource_id=conv.id,
                    details={"reasons": guard.reasons}, request_id=ctx.request_id,
                )
            )
            await self._convs.record_message(ctx, conv.id, MessageRole.USER, guard.text, run_id=run_id)
            await self._convs.record_message(ctx, conv.id, MessageRole.ASSISTANT, guard.user_message, run_id=run_id)
            return ChatResult(conversation_id=conv.id, run_id=run_id, status=status, answer=guard.user_message)

        await self._convs.record_message(ctx, conv.id, MessageRole.USER, guard.text, run_id=run_id)
        if m := _REMEMBER.match(guard.text):
            await self._memory.save(ctx, m.group(1))

        memories = await self._memory.relevant(ctx, guard.text, limit=self._settings.memory_top_k)
        if not memories:
            memories = await self._memory.list(ctx, limit=self._settings.memory_top_k)
        payload: dict[str, Any] = {
            "messages": [HumanMessage(content=guard.text)],
            "specialist_messages": [],
            "active_agent": "",
            "active_call_id": "",
            "active_task": "",
            "supervisor_iterations": 0,
            "specialist_steps": 0,
            "citations": [],
            "final_answer": "",
        }
        return await self._run_graph(ctx, conv.id, run_id, payload, memories)

    async def resume_approval(
        self,
        ctx: TenantContext,
        approval_id: str,
        action: ApprovalAction,
        *,
        edited_args: dict[str, Any] | None = None,
        reason: str = "",
    ) -> ChatResult:
        req, token = await self._approvals.decide(
            ctx, approval_id, action, edited_args=edited_args, reason=reason
        )
        run_id = new_id("run_")
        resume_payload = {
            "action": action.value,
            "approval_token": token or "",
            "final_args": req.final_args,
            "reason": reason,
        }
        return await self._run_graph(ctx, req.conversation_id, run_id, Command(resume=resume_payload), [])

    async def _run_graph(
        self,
        ctx: TenantContext,
        conversation_id: str,
        run_id: str,
        graph_input: Any,
        memories: list[Any],
    ) -> ChatResult:
        budget = RunBudget.from_settings(self._settings)
        run_ctx = RunContext(
            ctx=ctx, run_id=run_id, conversation_id=conversation_id, budget=budget, sink=self._sink
        )
        self._sink.emit(
            ExecutionEvent(
                type=EventType.RUN_STARTED, run_id=run_id, request_id=ctx.request_id,
                tenant_id=ctx.tenant_id, user_id=ctx.user_id, name="chat",
            )
        )
        self._orch.register_run(run_ctx, memories)
        config = {"configurable": {"thread_id": thread_id(ctx, conversation_id), "run_id": run_id}}
        try:
            out = await self._orch.graph.ainvoke(graph_input, config=config)
        except BudgetExceeded as exc:
            self._sink.emit(
                ExecutionEvent(
                    type=EventType.RUN_ERROR, run_id=run_id, request_id=ctx.request_id,
                    tenant_id=ctx.tenant_id, user_id=ctx.user_id, name="budget", status="error",
                    error=exc.message,
                )
            )
            msg = f"I stopped because the execution limit was reached ({exc.message}). Please narrow your request."
            await self._convs.record_message(ctx, conversation_id, MessageRole.ASSISTANT, msg, run_id=run_id)
            return ChatResult(
                conversation_id=conversation_id, run_id=run_id, status="error",
                answer=msg, budget=budget.snapshot(),
            )
        except HarnessError as exc:
            log.warning("harness error in run %s: %s", run_id, exc.message)
            self._sink.emit(
                ExecutionEvent(
                    type=EventType.RUN_ERROR, run_id=run_id, request_id=ctx.request_id,
                    tenant_id=ctx.tenant_id, user_id=ctx.user_id, name="harness", status="error",
                    error=exc.message,
                )
            )
            msg = "I could not complete your request due to a temporary service issue. Please try again."
            await self._convs.record_message(ctx, conversation_id, MessageRole.ASSISTANT, msg, run_id=run_id)
            return ChatResult(
                conversation_id=conversation_id, run_id=run_id, status="error",
                answer=msg, budget=budget.snapshot(),
            )
        finally:
            self._orch.unregister_run(run_id)

        if "__interrupt__" in out and out["__interrupt__"]:
            intr = out["__interrupt__"][0].value
            pending = PendingApprovalInfo(
                approval_id=str(intr["approval_id"]),
                tool_name=str(intr["tool_name"]),
                proposed_args=dict(intr["proposed_args"]),
                risk=str(intr["risk"]),
            )
            wait_msg = (
                f"Approval required before executing `{pending.tool_name}` "
                f"(approval_id: {pending.approval_id})."
            )
            self._sink.emit(
                ExecutionEvent(
                    type=EventType.APPROVAL, run_id=run_id, request_id=ctx.request_id,
                    tenant_id=ctx.tenant_id, user_id=ctx.user_id, name=pending.tool_name,
                    attributes={"approval_id": pending.approval_id, "status": "pending"},
                )
            )
            return ChatResult(
                conversation_id=conversation_id, run_id=run_id, status="waiting_approval",
                answer=wait_msg, pending_approval=pending, budget=budget.snapshot(),
            )

        raw_answer = str(out.get("final_answer") or "")
        if not raw_answer and out.get("messages"):
            last = out["messages"][-1]
            raw_answer = last.content if isinstance(last.content, str) else str(last.content)

        citations = [
            Citation.model_validate(c)
            for c in out.get("citations", [])
            if isinstance(c, dict) and "document_id" in c and "tenant_id" in c
        ]
        checked = await self._out_guard.check(raw_answer, ctx, citations)
        if checked.verdict.value != "allow":
            self._sink.emit(
                ExecutionEvent(
                    type=EventType.GUARDRAIL, run_id=run_id, request_id=ctx.request_id,
                    tenant_id=ctx.tenant_id, user_id=ctx.user_id, name="output_guard",
                    status="blocked", attributes={"verdict": checked.verdict.value, "reasons": checked.reasons},
                )
            )
        await self._convs.record_message(ctx, conversation_id, MessageRole.ASSISTANT, checked.text, run_id=run_id)
        self._sink.emit(
            ExecutionEvent(
                type=EventType.RUN_FINISHED, run_id=run_id, request_id=ctx.request_id,
                tenant_id=ctx.tenant_id, user_id=ctx.user_id, name="chat",
                attributes=budget.snapshot(),
            )
        )
        return ChatResult(
            conversation_id=conversation_id,
            run_id=run_id,
            status="completed",
            answer=checked.text,
            citations=citations if checked.verdict.value != "withheld" else [],
            budget=budget.snapshot(),
        )

    async def stream_message(
        self, ctx: TenantContext, message: str, *, conversation_id: str | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """SSE-friendly event stream for a chat turn."""
        yield {"event": "status", "data": {"status": "started"}}
        result = await self.send_message(ctx, message, conversation_id=conversation_id)
        if result.citations:
            yield {"event": "citations", "data": [c.model_dump() for c in result.citations]}
        if result.pending_approval:
            yield {
                "event": "approval_required",
                "data": {
                    "approval_id": result.pending_approval.approval_id,
                    "tool_name": result.pending_approval.tool_name,
                    "proposed_args": result.pending_approval.proposed_args,
                    "risk": result.pending_approval.risk,
                },
            }
        yield {
            "event": "message",
            "data": {
                "conversation_id": result.conversation_id,
                "run_id": result.run_id,
                "status": result.status,
                "answer": result.answer,
                "budget": result.budget,
            },
        }
