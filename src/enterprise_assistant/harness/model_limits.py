"""Model call limit.

input:   ModelRequest      output: ModelResponse
failure: FAIL_CLOSED - raises ModelCallLimitExceeded; the run-level handler turns it into a
         safe final answer. Counts *logical* calls (retries/fallbacks inside do not count).
"""

from __future__ import annotations

from enterprise_assistant.domain.exceptions import ModelCallLimitExceeded
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware


class ModelCallLimitMiddleware(Middleware):
    name = "model_call_limit"
    failure_policy = FailurePolicy.FAIL_CLOSED

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        b = request.run.budget
        if b.model_calls >= b.max_model_calls:
            raise ModelCallLimitExceeded(f"model call limit of {b.max_model_calls} reached")
        b.model_calls += 1
        return await call_next(request)
