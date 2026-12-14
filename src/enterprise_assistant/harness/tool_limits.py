"""Tool call limit.

input:   ToolRequest       output: ToolResult
failure: CONVERT - when the limit is hit the call is *not executed* and the model receives a
         blocked ToolResult telling it to stop calling tools and answer. This lets the agent
         loop finish gracefully instead of crashing the run.
"""

from __future__ import annotations

from enterprise_assistant.domain.tools import ToolResult
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware


class ToolCallLimitMiddleware(Middleware):
    name = "tool_call_limit"
    failure_policy = FailurePolicy.CONVERT

    async def wrap_tool_call(self, request, call_next):  # type: ignore[no-untyped-def]
        b = request.run.budget
        if b.tool_calls >= b.max_tool_calls:
            return ToolResult(
                tool_call_id=request.call.id,
                name=request.call.name,
                content=f"BLOCKED: tool call limit of {b.max_tool_calls} reached. Answer with what you have.",
                is_error=True,
                blocked=True,
                meta={"reason": "tool_call_limit"},
            )
        b.tool_calls += 1
        return await call_next(request)
