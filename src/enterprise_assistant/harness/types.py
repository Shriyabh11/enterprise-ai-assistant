"""Harness data types: what flows through middleware chains."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, BaseMessage

from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.domain.tools import ToolCall, ToolSpec

if TYPE_CHECKING:
    from enterprise_assistant.harness.events import EventSink
    from enterprise_assistant.harness.execution_budget import RunBudget


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    estimated: bool = False

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class RunContext:
    """Per-run (one chat turn) context. Created fresh for every run: no global state."""

    ctx: TenantContext
    run_id: str
    conversation_id: str
    budget: RunBudget
    sink: EventSink
    agent: str = "supervisor"

    def for_agent(self, agent: str) -> RunContext:
        return replace(self, agent=agent)  # shares budget and sink on purpose


@dataclass(frozen=True)
class ModelRequest:
    run: RunContext
    messages: list[BaseMessage]
    tools: list[ToolSpec] = field(default_factory=list)
    model_key: str = "main"  # which configured model: main | backup | router

    def evolve(self, **changes: Any) -> ModelRequest:
        return replace(self, **changes)


@dataclass(frozen=True)
class ModelResponse:
    message: AIMessage
    usage: Usage
    model: str


@dataclass(frozen=True)
class ToolRequest:
    run: RunContext
    call: ToolCall
    tool: ToolSpec
    allowed_tools: frozenset[str]  # the calling agent's allowlist
    approval_token: str | None = None  # present only after a verified human approval
    approved_args: dict[str, Any] | None = None

    def evolve(self, **changes: Any) -> ToolRequest:
        return replace(self, **changes)
