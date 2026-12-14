"""Signed tokens: the trust channel between the API/harness and MCP tool handlers.

Two token kinds, both HMAC-SHA256 over canonical JSON:

* **context token**  - who is calling (tenant, user, roles). Minted by backend code from the
  authenticated principal and injected by the harness into tool calls. MCP servers derive the
  tenant from this and nothing else, so even a tool argument like ``tenant_id`` is ignored.
* **approval token** - a human approved *this exact call*: bound to tenant, user, conversation,
  tool name and a digest of the exact arguments, single-use on the server.

Production note: this symmetric scheme is the scaffold. For independently deployed MCP
services, replace with asymmetric JWTs / OAuth on the transport. Verification sites stay the same.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.domain.exceptions import (
    AuthorizationError,
    InvalidTokenError,
    TenantBoundaryViolation,
)

Clock = Any  # callable returning epoch seconds; injectable for tests


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def args_digest(args: dict[str, Any]) -> str:
    """Digest of the exact tool arguments. Any edit to the arguments changes it."""
    return hashlib.sha256(canonical_json(args).encode()).hexdigest()


class TokenSigner:
    def __init__(self, secret: str, clock: Clock = time.time) -> None:
        if not secret:
            raise ValueError("signing secret must not be empty")
        self._key = secret.encode()
        self._clock = clock

    # -- generic ----------------------------------------------------------------------------
    def _sign(self, payload: dict[str, Any], ttl_s: int, kind: str) -> str:
        body = {**payload, "kind": kind, "exp": int(self._clock()) + ttl_s}
        raw = _b64(canonical_json(body).encode())
        sig = _b64(hmac.new(self._key, raw.encode(), hashlib.sha256).digest())
        return f"{raw}.{sig}"

    def _verify(self, token: str, kind: str) -> dict[str, Any]:
        try:
            raw, sig = token.split(".", 1)
            expected = _b64(hmac.new(self._key, raw.encode(), hashlib.sha256).digest())
            if not hmac.compare_digest(sig, expected):
                raise InvalidTokenError("bad signature")
            body = json.loads(_unb64(raw))
        except InvalidTokenError:
            raise
        except Exception as exc:
            raise InvalidTokenError("malformed token") from exc
        if body.get("kind") != kind:
            raise InvalidTokenError("wrong token kind")
        if int(body.get("exp", 0)) < int(self._clock()):
            raise InvalidTokenError("token expired")
        return body

    # -- context tokens ----------------------------------------------------------------------
    def sign_context(self, ctx: TenantContext, ttl_s: int = 120) -> str:
        return self._sign(
            {
                "tenant_id": ctx.tenant_id,
                "user_id": ctx.user_id,
                "roles": list(ctx.roles),
                "name": ctx.display_name,
                "request_id": ctx.request_id,
            },
            ttl_s,
            "ctx",
        )

    def verify_context(self, token: str) -> TenantContext:
        b = self._verify(token, "ctx")
        return TenantContext(
            tenant_id=b["tenant_id"],
            user_id=b["user_id"],
            roles=tuple(b.get("roles", ())),
            display_name=b.get("name", ""),
            request_id=b.get("request_id", ""),
        )

    # -- approval tokens ---------------------------------------------------------------------
    def sign_approval(
        self,
        *,
        approval_id: str,
        ctx: TenantContext,
        conversation_id: str,
        tool_name: str,
        args: dict[str, Any],
        ttl_s: int = 300,
    ) -> str:
        return self._sign(
            {
                "approval_id": approval_id,
                "tenant_id": ctx.tenant_id,
                "user_id": ctx.user_id,
                "conversation_id": conversation_id,
                "tool": tool_name,
                "args_digest": args_digest(args),
            },
            ttl_s,
            "approval",
        )

    def verify_approval(
        self,
        token: str,
        *,
        ctx: TenantContext,
        tool_name: str,
        args: dict[str, Any],
    ) -> dict[str, Any]:
        """Check the approval matches *this* tenant, user, tool and exact arguments."""
        b = self._verify(token, "approval")
        if b["tenant_id"] != ctx.tenant_id:
            raise TenantBoundaryViolation("approval belongs to another tenant")
        if b["user_id"] != ctx.user_id:
            raise AuthorizationError("approval was issued to a different user")
        if b["tool"] != tool_name:
            raise AuthorizationError("approval was issued for a different tool")
        if b["args_digest"] != args_digest(args):
            raise AuthorizationError("tool arguments differ from what was approved")
        return b


class ReplayGuard:
    """Server-side single-use enforcement for approval tokens (per server process)."""

    def __init__(self) -> None:
        self._used: set[str] = set()

    def consume(self, approval_id: str) -> None:
        if approval_id in self._used:
            raise AuthorizationError("approval already used")
        self._used.add(approval_id)
