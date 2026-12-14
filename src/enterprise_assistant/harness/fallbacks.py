"""Model fallback.

input:   ModelRequest      output: ModelResponse (from the backup model on primary failure)
failure: if the backup also fails, the *backup's* error propagates. Placed OUTSIDE retry, so
         the primary is retried first and the backup gets its own retries.
Budget/limit and security errors are never "fixed" by switching models and pass through.
"""

from __future__ import annotations

import logging

from enterprise_assistant.domain.exceptions import BudgetExceeded, ModelError, SecurityError
from enterprise_assistant.harness.events import EventType, ExecutionEvent
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware

log = logging.getLogger(__name__)


class ModelFallbackMiddleware(Middleware):
    name = "model_fallback"
    failure_policy = FailurePolicy.PROPAGATE

    def __init__(self, backup_key: str = "backup") -> None:
        self.backup_key = backup_key

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        try:
            return await call_next(request)
        except (BudgetExceeded, SecurityError):
            raise
        except ModelError as exc:
            if request.model_key == self.backup_key:
                raise
            log.warning("primary model failed (%s); falling back to %s", exc, self.backup_key)
            r = request.run
            r.sink.emit(
                ExecutionEvent(
                    type=EventType.MODEL_CALL, run_id=r.run_id, request_id=r.ctx.request_id,
                    tenant_id=r.ctx.tenant_id, user_id=r.ctx.user_id, agent=r.agent,
                    name="fallback", status="ok", attributes={"reason": exc.code},
                )
            )
            return await call_next(request.evolve(model_key=self.backup_key))
