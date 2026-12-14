"""LangGraph state schema for the supervisor + specialist orchestration."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AssistantState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    specialist_messages: list[BaseMessage]
    active_agent: str
    active_call_id: str
    active_task: str
    supervisor_iterations: int
    specialist_steps: int
    citations: list[dict[str, Any]]
    final_answer: str
