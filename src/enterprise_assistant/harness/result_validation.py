"""Tool result validation: the last check before a result reaches the model.

input:   ToolRequest -> downstream ToolResult
checks:  * tenant boundary: any ``tenant_id`` inside a JSON result must equal the caller's;
           otherwise the result is DISCARDED (never shown to the model) and reported blocked
         * size cap: oversized results are truncated with a marker
failure: FAIL_CLOSED for the tenant check (a result that cannot be validated is withheld).
"""

from __future__ import annotations

import json
from typing import Any

from enterprise_assistant.domain.exceptions import TenantBoundaryViolation
from enterprise_assistant.domain.tools import ToolResult
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware


def _tenant_ids(node: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "tenant_id" and isinstance(v, str):
                found.add(v)
            else:
                found |= _tenant_ids(v)
    elif isinstance(node, list):
        for v in node:
            found |= _tenant_ids(v)
    return found


class ToolResultValidationMiddleware(Middleware):
    name = "tool_result_validation"
    failure_policy = FailurePolicy.FAIL_CLOSED

    def __init__(self, max_chars: int = 12_000) -> None:
        self.max_chars = max_chars

    async def wrap_tool_call(self, request, call_next):  # type: ignore[no-untyped-def]
        result: ToolResult = await call_next(request)
        if result.is_error:
            return result
        try:
            parsed = json.loads(result.content)
        except (ValueError, TypeError):
            parsed = None
        if parsed is not None:
            foreign = _tenant_ids(parsed) - {request.run.ctx.tenant_id}
            if foreign:
                raise TenantBoundaryViolation(
                    f"tool {request.call.name} returned data for another tenant; result withheld"
                )
        if len(result.content) > self.max_chars:
            result.content = result.content[: self.max_chars] + "\n...[truncated]"
        return result
