"""Telemetry middleware: structured events for every model and tool call.

OUTERMOST in both chains so it measures everything inside (retries, fallbacks, guards).
input/output: pass-through. failure: PROPAGATE - records the error event, re-raises.
Tool arguments are recorded by *key only* (values may contain sensitive data).
"""

from __future__ import annotations

import time

from enterprise_assistant.harness.events import EventType, ExecutionEvent
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware
from enterprise_assistant.harness.types import RunContext


def _base(run: RunContext, type_: EventType, name: str) -> dict[str, object]:
    return {
        "type": type_, "run_id": run.run_id, "request_id": run.ctx.request_id,
        "tenant_id": run.ctx.tenant_id, "user_id": run.ctx.user_id, "agent": run.agent, "name": name,
    }


class TelemetryMiddleware(Middleware):
    name = "telemetry"
    failure_policy = FailurePolicy.PROPAGATE

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        run, began = request.run, time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            run.sink.emit(ExecutionEvent(
                **_base(run, EventType.MODEL_CALL, request.model_key), status="error",  # type: ignore[arg-type]
                latency_ms=round((time.perf_counter() - began) * 1000, 2),
                error=f"{type(exc).__name__}: {exc}"[:300],
            ))
            raise
        run.sink.emit(ExecutionEvent(
            **_base(run, EventType.MODEL_CALL, response.model),  # type: ignore[arg-type]
            latency_ms=round((time.perf_counter() - began) * 1000, 2),
            input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens,
            attributes={"model_key": request.model_key, "estimated_usage": response.usage.estimated,
                        "tool_calls": [c["name"] for c in response.message.tool_calls]},
        ))
        return response

    async def wrap_tool_call(self, request, call_next):  # type: ignore[no-untyped-def]
        run, began = request.run, time.perf_counter()
        attrs = {"args_keys": sorted(request.call.args), "server": request.tool.server}
        try:
            result = await call_next(request)
        except Exception as exc:
            run.sink.emit(ExecutionEvent(
                **_base(run, EventType.TOOL_CALL, request.call.name), status="error",  # type: ignore[arg-type]
                latency_ms=round((time.perf_counter() - began) * 1000, 2),
                error=f"{type(exc).__name__}: {exc}"[:300], attributes=attrs,
            ))
            raise
        status = "blocked" if result.blocked else "error" if result.is_error else "ok"
        run.sink.emit(ExecutionEvent(
            **_base(run, EventType.TOOL_CALL, request.call.name), status=status,  # type: ignore[arg-type]
            latency_ms=round((time.perf_counter() - began) * 1000, 2),
            error=result.content[:200] if status != "ok" else None, attributes=attrs,
        ))
        return result
