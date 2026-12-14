"""Tool permission screening (harness-level, first of two enforcement points).

input:   ToolRequest       output: ToolResult (blocked) or the downstream result
checks:  1. tool is in the calling agent's allowlist
         2. caller's role may use a tool of this risk (viewers are read-only)
         3. model-supplied reserved args (ctx_token, tenant_id, ...) are stripped
         4. risky tools need a human-approval token that matches THIS tenant/user/tool/exact args
failure: FAIL_CLOSED - any doubt blocks the call and emits an audit-worthy event.
The MCP handler repeats checks 2 and 4 independently.
"""

from __future__ import annotations

from enterprise_assistant.domain.exceptions import AuthorizationError
from enterprise_assistant.domain.tools import ToolResult
from enterprise_assistant.guardrails.policies import ToolPolicy
from enterprise_assistant.guardrails.tool_risk import classify_tool
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware
from enterprise_assistant.security.authorization import require_can_use
from enterprise_assistant.security.tokens import TokenSigner
from enterprise_assistant.security.tool_gate import business_args


class ToolPermissionMiddleware(Middleware):
    name = "tool_permission"
    failure_policy = FailurePolicy.FAIL_CLOSED

    def __init__(self, policy: ToolPolicy, signer: TokenSigner) -> None:
        self.policy, self.signer = policy, signer

    async def wrap_tool_call(self, request, call_next):  # type: ignore[no-untyped-def]
        call, ctx = request.call, request.run.ctx
        if call.name not in request.allowed_tools:
            raise AuthorizationError(f"tool {call.name!r} is not available to agent {request.run.agent!r}")
        assessment = classify_tool(self.policy, call.name, call.args)
        require_can_use(ctx, call.name, assessment.risk)
        args = business_args(call.args)  # model can never inject ctx_token / tenant_id / ...
        request = request.evolve(call=type(call)(call.id, call.name, args))
        if assessment.requires_approval:
            if not request.approval_token:
                raise AuthorizationError(f"{call.name} requires human approval before execution")
            self.signer.verify_approval(
                request.approval_token, ctx=ctx, tool_name=call.name, args=args
            )
        result: ToolResult = await call_next(request)
        return result
