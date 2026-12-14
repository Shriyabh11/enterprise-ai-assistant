"""Memory service: long-term user memory scoped to (tenant, user)."""

from __future__ import annotations

from enterprise_assistant.domain.entities import MemoryItem, TenantContext
from enterprise_assistant.domain.exceptions import NotFoundError
from enterprise_assistant.domain.interfaces import MemoryStore


class MemoryService:
    def __init__(self, store: MemoryStore) -> None:
        self._store = store

    async def save(self, ctx: TenantContext, content: str) -> MemoryItem:
        return await self._store.save(ctx, content)

    async def relevant(self, ctx: TenantContext, query: str, limit: int = 5) -> list[MemoryItem]:
        return await self._store.search(ctx, query, limit=limit)

    async def list(self, ctx: TenantContext, limit: int = 100) -> list[MemoryItem]:
        return await self._store.list(ctx, limit=limit)

    async def update(self, ctx: TenantContext, memory_id: str, content: str) -> MemoryItem:
        updated = await self._store.update(ctx, memory_id, content)
        if updated is None:
            raise NotFoundError(f"memory {memory_id!r} not found")
        return updated

    async def delete(self, ctx: TenantContext, memory_id: str) -> None:
        deleted = await self._store.delete(ctx, memory_id)
        if not deleted:
            raise NotFoundError(f"memory {memory_id!r} not found")
