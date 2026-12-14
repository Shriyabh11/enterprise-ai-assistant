"""Retry and error-handling middleware (model and tool).

Retries apply only to *transient* errors (``TransientModelError`` / ``TransientToolError``).
Bad input, authorization failures and server-reported tool errors are never retried.
Backoff is exponential with a cap; the sleep function is injectable so tests run instantly.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from enterprise_assistant.domain.exceptions import (
    HarnessError,
    SecurityError,
    ToolError,
    TransientModelError,
    TransientToolError,
)
from enterprise_assistant.domain.tools import ToolResult
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware

log = logging.getLogger(__name__)
Sleep = Callable[[float], Awaitable[None]]


def backoff(attempt: int, base: float, cap: float) -> float:
    return min(cap, base * (2**attempt))


class ModelRetryMiddleware(Middleware):
    """input: ModelRequest | output: ModelResponse | failure: PROPAGATE after ``max_retries``
    (the original error is re-raised so ModelFallback / the run handler can react)."""

    name = "model_retry"
    failure_policy = FailurePolicy.PROPAGATE

    def __init__(
        self, max_retries: int = 2, base_delay_s: float = 0.5, max_delay_s: float = 8.0,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self.max_retries, self.base, self.cap, self._sleep = max_retries, base_delay_s, max_delay_s, sleep

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        for attempt in range(self.max_retries + 1):
            try:
                return await call_next(request)
            except TransientModelError as exc:
                if attempt >= self.max_retries:
                    raise
                delay = backoff(attempt, self.base, self.cap)
                log.warning("model call failed (%s); retry %d in %.1fs", exc, attempt + 1, delay)
                await self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover


class ToolRetryMiddleware(Middleware):
    """input: ToolRequest | output: ToolResult | failure: PROPAGATE after ``max_retries``
    (``ToolErrorMiddleware`` sits OUTSIDE this one and converts the final failure)."""

    name = "tool_retry"
    failure_policy = FailurePolicy.PROPAGATE

    def __init__(
        self, max_retries: int = 2, base_delay_s: float = 0.5, max_delay_s: float = 8.0,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self.max_retries, self.base, self.cap, self._sleep = max_retries, base_delay_s, max_delay_s, sleep

    async def wrap_tool_call(self, request, call_next):  # type: ignore[no-untyped-def]
        for attempt in range(self.max_retries + 1):
            try:
                return await call_next(request)
            except TransientToolError as exc:
                if attempt >= self.max_retries:
                    raise
                await self._sleep(backoff(attempt, self.base, self.cap))
                log.warning("tool %s failed (%s); retry %d", request.call.name, exc, attempt + 1)
        raise AssertionError("unreachable")  # pragma: no cover


class ToolErrorMiddleware(Middleware):
    """input: ToolRequest | output: ToolResult (is_error=True on failure)
    failure: CONVERT - a failing tool becomes a message the model can read; the run continues.
    Security errors are converted too but flagged ``blocked`` and never leak internals."""

    name = "tool_error"
    failure_policy = FailurePolicy.CONVERT

    async def wrap_tool_call(self, request, call_next):  # type: ignore[no-untyped-def]
        try:
            return await call_next(request)
        except SecurityError as exc:
            return ToolResult(
                request.call.id, request.call.name, f"BLOCKED: {exc.message}",
                is_error=True, blocked=True, meta={"reason": exc.code},
            )
        except (ToolError, HarnessError) as exc:
            return ToolResult(
                request.call.id, request.call.name,
                f"ERROR: {request.call.name} failed: {exc.message}",
                is_error=True, meta={"reason": exc.code},
            )
        except Exception as exc:  # noqa: BLE001 - unknown tool bug must not crash the run
            log.exception("unexpected tool failure in %s", request.call.name)
            return ToolResult(
                request.call.id, request.call.name,
                f"ERROR: {request.call.name} failed unexpectedly ({type(exc).__name__}).",
                is_error=True, meta={"reason": "unexpected"},
            )
