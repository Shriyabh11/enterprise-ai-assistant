"""Gate used by MCP tool handlers (and anything else that executes actions).

This is the authoritative check. The harness screens calls too, but a handler never trusts
its caller: it re-derives identity from a signed context token and, for mutations, re-verifies
the approval against the *exact arguments it received*.
"""

from __future__ import annotations

from typing import Any

from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.domain.exceptions import AuthorizationError, InvalidTokenError
from enterprise_assistant.domain.tools import RESERVED_ARGS, ToolRisk
from enterprise_assistant.security.authorization import require_can_use
from enterprise_assistant.security.tokens import ReplayGuard, TokenSigner


def business_args(args: dict[str, Any]) -> dict[str, Any]:
    """The arguments an approval is bound to: everything except backend-injected values."""
    return {k: v for k, v in args.items() if k not in RESERVED_ARGS}


class ToolGate:
    def __init__(self, signer: TokenSigner, replay: ReplayGuard | None = None) -> None:
        self._signer = signer
        self._replay = replay or ReplayGuard()

    def identify(self, ctx_token: str) -> TenantContext:
        if not ctx_token:
            raise InvalidTokenError("missing context token")
        return self._signer.verify_context(ctx_token)

    def authorize(
        self,
        ctx_token: str,
        *,
        tool_name: str,
        risk: ToolRisk,
        approval_token: str = "",
        args: dict[str, Any] | None = None,
    ) -> TenantContext:
        """Identify the caller; for mutating tools also enforce role + exact-args approval."""
        ctx = self.identify(ctx_token)
        require_can_use(ctx, tool_name, risk)
        if risk != ToolRisk.READ:
            if not approval_token:
                raise AuthorizationError(f"{tool_name} requires human approval")
            claims = self._signer.verify_approval(
                approval_token, ctx=ctx, tool_name=tool_name, args=business_args(args or {})
            )
            self._replay.consume(claims["approval_id"])
        return ctx
