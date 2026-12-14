"""Structured execution events and sinks.

Every model call, tool call, guardrail decision and run outcome is an ``ExecutionEvent``.
Sinks are pluggable: structured logs, in-memory (tests / local trace viewer), metrics, and the
Langfuse adapter all implement ``EventSink``.
"""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, Field

from enterprise_assistant.domain.entities import utcnow


class EventType(StrEnum):
    RUN_STARTED = "run.started"
    RUN_FINISHED = "run.finished"
    RUN_ERROR = "run.error"
    AGENT_STEP = "agent.step"
    MODEL_CALL = "model.call"
    TOOL_CALL = "tool.call"
    GUARDRAIL = "guardrail.decision"
    APPROVAL = "approval.event"


class ExecutionEvent(BaseModel):
    type: EventType
    run_id: str
    request_id: str = ""
    tenant_id: str = ""
    user_id: str = ""
    agent: str = ""
    name: str = ""  # tool name / model name / guardrail name
    status: str = "ok"  # ok | error | blocked
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    timestamp: Any = Field(default_factory=utcnow)


class EventSink(Protocol):
    def emit(self, event: ExecutionEvent) -> None: ...


class NullSink:
    def emit(self, event: ExecutionEvent) -> None:
        return None


class InMemoryEventSink:
    def __init__(self, max_events: int = 10_000) -> None:
        self.events: list[ExecutionEvent] = []
        self._max = max_events

    def emit(self, event: ExecutionEvent) -> None:
        self.events.append(event)
        if len(self.events) > self._max:
            del self.events[: self._max // 10]

    def of_type(self, type_: EventType) -> list[ExecutionEvent]:
        return [e for e in self.events if e.type == type_]

    def for_run(self, run_id: str) -> list[ExecutionEvent]:
        return [e for e in self.events if e.run_id == run_id]

    def tool_names(self, run_id: str | None = None) -> list[str]:
        evs = self.events if run_id is None else self.for_run(run_id)
        return [e.name for e in evs if e.type == EventType.TOOL_CALL and e.status == "ok"]


class LoggingEventSink:
    """Emit each event as one structured log record (JSON when log_json is enabled)."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._log = logger or logging.getLogger("enterprise_assistant.events")

    def emit(self, event: ExecutionEvent) -> None:
        level = logging.WARNING if event.status in {"error", "blocked"} else logging.INFO
        self._log.log(
            level, event.type.value, extra={"event": event.model_dump(mode="json", exclude_none=True)}
        )


class CompositeSink:
    """Fan out to several sinks. A failing sink must never break a run."""

    def __init__(self, *sinks: EventSink) -> None:
        self._sinks = list(sinks)

    def add(self, sink: EventSink) -> None:
        self._sinks.append(sink)

    def emit(self, event: ExecutionEvent) -> None:
        for s in self._sinks:
            try:
                s.emit(event)
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).exception("event sink failed")
