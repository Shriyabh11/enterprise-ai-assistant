"""Long-term memory store, scoped to (tenant, user). Not the message table, not checkpoints."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from enterprise_assistant.domain.entities import MemoryItem, TenantContext, utcnow
from enterprise_assistant.infrastructure.database.models import MemoryItemRow
from enterprise_assistant.knowledge.retrieval import tokenize


def _item(r: MemoryItemRow) -> MemoryItem:
    return MemoryItem(
        id=r.id, tenant_id=r.tenant_id, user_id=r.user_id, content=r.content,
        created_at=r.created_at, updated_at=r.updated_at,
    )


def _scope(ctx: TenantContext):  # type: ignore[no-untyped-def]
    return (MemoryItemRow.tenant_id == ctx.tenant_id, MemoryItemRow.user_id == ctx.user_id)


class SqlMemoryStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def save(self, ctx: TenantContext, content: str) -> MemoryItem:
        item = MemoryItem(tenant_id=ctx.tenant_id, user_id=ctx.user_id, content=content.strip())
        async with self._sessions() as s, s.begin():
            s.add(MemoryItemRow(**item.model_dump()))
        return item

    async def list(self, ctx: TenantContext, limit: int = 100) -> list[MemoryItem]:
        async with self._sessions() as s:
            rows = (
                await s.execute(
                    select(MemoryItemRow).where(*_scope(ctx)).order_by(MemoryItemRow.created_at.desc()).limit(limit)
                )
            ).scalars()
            return [_item(r) for r in rows]

    async def search(self, ctx: TenantContext, query: str, limit: int = 5) -> list[MemoryItem]:
        q = set(tokenize(query))
        scored = []
        for item in await self.list(ctx, limit=500):
            overlap = len(q & set(tokenize(item.content)))
            if overlap:
                scored.append((overlap, item))
        scored.sort(key=lambda t: t[0], reverse=True)
        return [i for _, i in scored[:limit]]

    async def update(self, ctx: TenantContext, memory_id: str, content: str) -> MemoryItem | None:
        async with self._sessions() as s, s.begin():
            row = (
                await s.execute(select(MemoryItemRow).where(*_scope(ctx), MemoryItemRow.id == memory_id))
            ).scalar_one_or_none()
            if row is None:
                return None
            row.content, row.updated_at = content.strip(), utcnow()
            return _item(row)

    async def delete(self, ctx: TenantContext, memory_id: str) -> bool:
        async with self._sessions() as s, s.begin():
            res = await s.execute(delete(MemoryItemRow).where(*_scope(ctx), MemoryItemRow.id == memory_id))
            return (res.rowcount or 0) > 0  # type: ignore[attr-defined]
