"""Tenant-scoped naming helpers. One place decides how tenant identity is embedded in keys."""

from __future__ import annotations

from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.domain.exceptions import ValidationFailure


def thread_id(ctx: TenantContext, conversation_id: str) -> str:
    """LangGraph checkpoint thread id. Includes the tenant so two tenants can never share (or
    guess) a checkpoint even if conversation ids collide."""
    if ":" in conversation_id:
        raise ValidationFailure("invalid conversation id")
    return f"{ctx.tenant_id}:{conversation_id}"


def memory_namespace(ctx: TenantContext) -> tuple[str, str]:
    return (ctx.tenant_id, ctx.user_id)
