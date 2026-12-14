"""Approval repository (tenant+user scoped)."""

from __future__ import annotations

from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from enterprise_assistant.approvals.models import ApprovalRequest, ApprovalStatus
from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.infrastructure.database.models import ApprovalRequestRow


class ApprovalRepository(Protocol):
    async def add(self, req: ApprovalRequest) -> ApprovalRequest: ...
    async def get(self, ctx: TenantContext, approval_id: str) -> ApprovalRequest | None: ...
    async def get_by_call(
        self, ctx: TenantContext, conversation_id: str, tool_call_id: str
    ) -> ApprovalRequest | None: ...
    async def list_pending(self, ctx: TenantContext) -> list[ApprovalRequest]: ...
    async def update(self, req: ApprovalRequest) -> ApprovalRequest: ...


def _to(r: ApprovalRequestRow) -> ApprovalRequest:
    return ApprovalRequest(
        id=r.id, tenant_id=r.tenant_id, user_id=r.user_id, conversation_id=r.conversation_id,
        tool_call_id=r.tool_call_id, tool_name=r.tool_name, proposed_args=r.proposed_args,
        args_digest=r.args_digest, final_args=r.final_args, status=ApprovalStatus(r.status),
        decided_by=r.decided_by, reason=r.reason, created_at=r.created_at, expires_at=r.expires_at,
        decided_at=r.decided_at,
    )


class SqlApprovalRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, req: ApprovalRequest) -> ApprovalRequest:
        async with self._sessions() as s, s.begin():
            s.add(ApprovalRequestRow(**{**req.model_dump(), "status": req.status.value}))
        return req

    async def get(self, ctx: TenantContext, approval_id: str) -> ApprovalRequest | None:
        async with self._sessions() as s:
            row = (
                await s.execute(
                    select(ApprovalRequestRow).where(
                        ApprovalRequestRow.tenant_id == ctx.tenant_id,
                        ApprovalRequestRow.user_id == ctx.user_id,
                        ApprovalRequestRow.id == approval_id,
                    )
                )
            ).scalar_one_or_none()
        return _to(row) if row else None

    async def get_by_call(
        self, ctx: TenantContext, conversation_id: str, tool_call_id: str
    ) -> ApprovalRequest | None:
        async with self._sessions() as s:
            row = (
                await s.execute(
                    select(ApprovalRequestRow).where(
                        ApprovalRequestRow.tenant_id == ctx.tenant_id,
                        ApprovalRequestRow.user_id == ctx.user_id,
                        ApprovalRequestRow.conversation_id == conversation_id,
                        ApprovalRequestRow.tool_call_id == tool_call_id,
                    )
                )
            ).scalar_one_or_none()
        return _to(row) if row else None

    async def list_pending(self, ctx: TenantContext) -> list[ApprovalRequest]:
        async with self._sessions() as s:
            rows = (
                await s.execute(
                    select(ApprovalRequestRow)
                    .where(
                        ApprovalRequestRow.tenant_id == ctx.tenant_id,
                        ApprovalRequestRow.user_id == ctx.user_id,
                        ApprovalRequestRow.status == ApprovalStatus.PENDING.value,
                    )
                    .order_by(ApprovalRequestRow.created_at)
                )
            ).scalars()
            return [_to(r) for r in rows]

    async def update(self, req: ApprovalRequest) -> ApprovalRequest:
        async with self._sessions() as s, s.begin():
            row = (
                await s.execute(
                    select(ApprovalRequestRow).where(
                        ApprovalRequestRow.tenant_id == req.tenant_id,
                        ApprovalRequestRow.user_id == req.user_id,
                        ApprovalRequestRow.id == req.id,
                    )
                )
            ).scalar_one()
            row.status = req.status.value
            row.final_args = req.final_args
            row.decided_by = req.decided_by
            row.reason = req.reason
            row.decided_at = req.decided_at
        return req
