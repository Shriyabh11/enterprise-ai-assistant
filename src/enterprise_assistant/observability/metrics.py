"""In-process metrics & trace aggregation derived from ExecutionEvents."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from enterprise_assistant.harness.events import EventType, ExecutionEvent


@dataclass
class MetricsSnapshot:
    total_runs: int = 0
    total_model_calls: int = 0
    total_tool_calls: int = 0
    blocked_calls: int = 0
    errors: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    avg_model_latency_ms: float = 0.0


class MetricsSink:
    """EventSink that maintains lightweight in-memory counters."""

    def __init__(self) -> None:
        self._counts: dict[str, int] = defaultdict(int)
        self._model_latencies: list[float] = []
        self._input_tokens = 0
        self._output_tokens = 0

    def emit(self, event: ExecutionEvent) -> None:
        if event.type == EventType.RUN_STARTED:
            self._counts["runs"] += 1
        elif event.type == EventType.MODEL_CALL:
            self._counts["model_calls"] += 1
            if event.latency_ms is not None:
                self._model_latencies.append(event.latency_ms)
            self._input_tokens += event.input_tokens or 0
            self._output_tokens += event.output_tokens or 0
        elif event.type == EventType.TOOL_CALL:
            self._counts["tool_calls"] += 1
        if event.status == "blocked":
            self._counts["blocked"] += 1
        elif event.status == "error":
            self._counts["errors"] += 1

    def snapshot(self) -> MetricsSnapshot:
        avg = (
            round(sum(self._model_latencies) / len(self._model_latencies), 2)
            if self._model_latencies
            else 0.0
        )
        return MetricsSnapshot(
            total_runs=self._counts["runs"],
            total_model_calls=self._counts["model_calls"],
            total_tool_calls=self._counts["tool_calls"],
            blocked_calls=self._counts["blocked"],
            errors=self._counts["errors"],
            total_input_tokens=self._input_tokens,
            total_output_tokens=self._output_tokens,
            avg_model_latency_ms=avg,
        )
