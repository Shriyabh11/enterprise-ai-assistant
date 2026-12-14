"""Per-run execution budget: counters and limits for model calls, tool calls, tokens, time.

One ``RunBudget`` is created per run and shared by the supervisor and all specialists, so
delegation cannot be used to dodge limits. Enforcement is done by middleware that reads it.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from enterprise_assistant.config.settings import Settings
from enterprise_assistant.domain.exceptions import ExecutionBudgetExceeded
from enterprise_assistant.harness.middleware import Middleware
from enterprise_assistant.harness.types import ModelRequest, ModelResponse


@dataclass
class RunBudget:
    max_model_calls: int = 12
    max_tool_calls: int = 10
    max_tokens: int = 40_000
    max_seconds: float = 120.0
    clock: Callable[[], float] = time.monotonic
    model_calls: int = 0
    tool_calls: int = 0
    tokens: int = 0
    started: float = field(init=False)

    def __post_init__(self) -> None:
        self.started = self.clock()

    @classmethod
    def from_settings(cls, s: Settings) -> RunBudget:
        return cls(
            max_model_calls=s.max_model_calls_per_run,
            max_tool_calls=s.max_tool_calls_per_run,
            max_tokens=s.max_tokens_per_run,
            max_seconds=s.max_seconds_per_run,
        )

    @property
    def elapsed(self) -> float:
        return self.clock() - self.started

    def snapshot(self) -> dict[str, float | int]:
        return {
            "model_calls": self.model_calls,
            "tool_calls": self.tool_calls,
            "tokens": self.tokens,
            "elapsed_s": round(self.elapsed, 3),
        }


class ExecutionBudgetMiddleware(Middleware):
    """Wall-clock and token budget.

    input:   ModelRequest          output: ModelResponse (tokens recorded)
    failure: FAIL_CLOSED - raises ExecutionBudgetExceeded *before* spending more.
    """

    name = "execution_budget"

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        b = request.run.budget
        if b.elapsed > b.max_seconds:
            raise ExecutionBudgetExceeded(f"time budget of {b.max_seconds}s exhausted")
        if b.tokens >= b.max_tokens:
            raise ExecutionBudgetExceeded(f"token budget of {b.max_tokens} exhausted")
        response: ModelResponse = await call_next(request)
        b.tokens += response.usage.total
        return response


__all__ = ["ExecutionBudgetMiddleware", "ModelRequest", "RunBudget"]
