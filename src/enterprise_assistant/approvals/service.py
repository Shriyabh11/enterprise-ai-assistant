"""Approval service: manages the human-approval lifecycle and mints signed approval tokens.

Every approval is bound to (tenant, user, conversation, tool_name, exact arguments).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from enterprise_assistant.approvals.models import (
    ApprovalAction,
    ApprovalRequest,
    ApprovalStatus,
    next_status,
)
from enterprise_assistant.domain.entities import AuditEvent, TenantContext, utcnow
from enterprise_assistant.domain.exceptions import (
    ApprovalExpiredError,
    NotFoundError,
)
from enterprise_assistant.domain.interfaces import AuditRepository
from enterprise_assistant.infrastructure.database.repositories.approvals import ApprovalRepository
from enterprise_assistant.security.tokens import TokenSigner, args_digest
from enterprise_assistant.security.tool_gate import business_args


class ApprovalService:
    def __init__(
        self,
        repo: ApprovalRepository,
        audit: AuditRepository,
        signer: TokenSigner,
        ttl_s: int = 900,
    ) -> None:
        self._repo = repo
        self._audit = audit
        self._signer = signer
        self._ttl_s = ttl_s

    async def create_or_get_pending(
        self,
        ctx: TenantContext,
        *,
        conversation_id: str,
        tool_call_id: str,
        tool_name: str,
        proposed_args: dict[str, Any],
    ) -> ApprovalRequest:
        existing = await self._repo.get_by_call(ctx, conversation_id, tool_call_id)
        if existing is not None:
            return existing
        clean = business_args(proposed_args)
        req = ApprovalRequest(
            tenant_id=ctx.tenant_id,
            user_id=ctx.user_id,
            conversation_id=conversation_id,
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            proposed_args=clean,
            args_digest=args_digest(clean),
            expires_at=utcnow() + timedelta(seconds=self._ttl_s),
        )
        await self._repo.add(req)
        await self._audit.record(
            AuditEvent(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                action="approval.requested",
                resource_type="approval_request",
                resource_id=req.id,
                details={"tool": tool_name, "conversation_id": conversation_id},
                request_id=ctx.request_id,
            )
        )
        return req

    async def get(self, ctx: TenantContext, approval_id: str) -> ApprovalRequest:
        req = await self._repo.get(ctx, approval_id)
        if req is None:
            raise NotFoundError(f"approval {approval_id!r} not found")
        return req

    async def list_pending(self, ctx: TenantContext) -> list[ApprovalRequest]:
        return await self._repo.list_pending(ctx)

    async def decide(
        self,
        ctx: TenantContext,
        approval_id: str,
        action: ApprovalAction,
        *,
        edited_args: dict[str, Any] | None = None,
        reason: str = "",
    ) -> tuple[ApprovalRequest, str | None]:
        """Transition PENDING -> APPROVED / EDITED_APPROVED / REJECTED / EXPIRED.

        Returns (updated_request, signed_approval_token_or_None).
        """
        req = await self.get(ctx, approval_id)
        if req.status == ApprovalStatus.PENDING and utcnow() > req.expires_at:
            req.status = next_status(req.status, ApprovalAction.EXPIRE)
            req.decided_at = utcnow()
            await self._repo.update(req)
            raise ApprovalExpiredError("approval request has expired")

        new_status = next_status(req.status, action)
        final_args: dict[str, Any] | None = None
        token: str | None = None

        if action in (ApprovalAction.APPROVE, ApprovalAction.EDIT):
            final_args = business_args(edited_args if (action == ApprovalAction.EDIT and edited_args is not None) else req.proposed_args)
            token = self._signer.sign_approval(
                approval_id=req.id,
                ctx=ctx,
                conversation_id=req.conversation_id,
                tool_name=req.tool_name,
                args=final_args,
                ttl_s=self._ttl_s,
            )

        req.status = new_status
        req.final_args = final_args
        req.decided_by = ctx.user_id
        req.reason = reason
        req.decided_at = utcnow()
        await self._repo.update(req)
        await self._audit.record(
            AuditEvent(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                action=f"approval.{new_status.value}",
                resource_type="approval_request",
                resource_id=req.id,
                details={"tool": req.tool_name, "reason": reason},
                request_id=ctx.request_id,
            )
        )
        return req, token
