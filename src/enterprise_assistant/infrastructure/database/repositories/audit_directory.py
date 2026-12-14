"""Audit log and tenant/user directory repositories."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from enterprise_assistant.domain.entities import AuditEvent, Tenant, TenantContext, User
from enterprise_assistant.infrastructure.database.models import (
    AuditEventRow,
    RoleRow,
    TenantRow,
    UserRoleRow,
    UserRow,
)


class SqlAuditRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record(self, event: AuditEvent) -> None:
        async with self._sessions() as s, s.begin():
            s.add(AuditEventRow(**event.model_dump()))

    async def list(self, ctx: TenantContext, action: str | None = None, limit: int = 100) -> list[AuditEvent]:
        stmt = select(AuditEventRow).where(AuditEventRow.tenant_id == ctx.tenant_id)
        if action:
            stmt = stmt.where(AuditEventRow.action == action)
        async with self._sessions() as s:
            rows = (await s.execute(stmt.order_by(AuditEventRow.created_at.desc()).limit(limit))).scalars()
            return [
                AuditEvent(
                    id=r.id, tenant_id=r.tenant_id, user_id=r.user_id, action=r.action,
                    resource_type=r.resource_type, resource_id=r.resource_id, details=r.details,
                    request_id=r.request_id, created_at=r.created_at,
                )
                for r in rows
            ]


class SqlDirectoryRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def upsert_tenant(self, tenant: Tenant) -> None:
        async with self._sessions() as s, s.begin():
            if await s.get(TenantRow, tenant.id) is None:
                s.add(TenantRow(**tenant.model_dump()))

    async def upsert_user(self, user: User) -> None:
        async with self._sessions() as s, s.begin():
            if await s.get(UserRow, user.id) is None:
                s.add(UserRow(id=user.id, tenant_id=user.tenant_id, email=user.email,
                              display_name=user.display_name, is_active=user.is_active))
            for name in user.roles:
                role = (
                    await s.execute(select(RoleRow).where(RoleRow.tenant_id == user.tenant_id, RoleRow.name == name))
                ).scalar_one_or_none()
                if role is None:
                    role = RoleRow(tenant_id=user.tenant_id, name=name)
                    s.add(role)
                    await s.flush()
                link = await s.get(UserRoleRow, (user.tenant_id, user.id, role.id))
                if link is None:
                    s.add(UserRoleRow(tenant_id=user.tenant_id, user_id=user.id, role_id=role.id))

    async def get_tenant(self, tenant_id: str) -> Tenant | None:
        async with self._sessions() as s:
            r = await s.get(TenantRow, tenant_id)
        return Tenant(id=r.id, name=r.name, is_active=r.is_active, created_at=r.created_at) if r else None
