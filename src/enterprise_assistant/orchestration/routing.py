"""Conditional edge routing functions for the LangGraph state machine."""

from __future__ import annotations

from enterprise_assistant.orchestration.state import AssistantState


def route_after_supervisor(state: AssistantState) -> str:
    if state.get("active_agent"):
        return "specialist_model"
    return "end"


def route_after_specialist_model(state: AssistantState) -> str:
    msgs = state.get("specialist_messages") or []
    if msgs and getattr(msgs[-1], "tool_calls", None):
        return "execute_tools"
    return "supervisor"


def route_after_tools(state: AssistantState, max_specialist_steps: int) -> str:
    if state.get("specialist_steps", 0) >= max_specialist_steps:
        return "specialist_finalize"
    return "specialist_model"
