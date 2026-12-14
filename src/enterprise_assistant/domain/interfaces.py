"""Ports (repository/service interfaces) implemented in ``infrastructure``.

Every method takes the trusted ``TenantContext`` (or a tenant id) as its first argument and the
implementations scope every query by it. There is no "get by id only" method anywhere.
"""

from __future__ import annotations

from typing import Protocol

from enterprise_assistant.domain.entities import (
    AuditEvent,
    Conversation,
    MemoryItem,
    Message,
    Tenant,
    TenantContext,
    User,
)


class ConversationRepository(Protocol):
    async def create(self, conversation: Conversation) -> Conversation: ...
    async def get(self, ctx: TenantContext, conversation_id: str) -> Conversation | None: ...
    async def list(self, ctx: TenantContext, limit: int = 50) -> list[Conversation]: ...
    async def add_message(self, ctx: TenantContext, message: Message) -> Message: ...
    async def list_messages(self, ctx: TenantContext, conversation_id: str, limit: int = 200) -> list[Message]: ...


class MemoryStore(Protocol):
    """Long-term, per (tenant, user) memory. Never mixed with messages or checkpoints."""

    async def save(self, ctx: TenantContext, content: str) -> MemoryItem: ...
    async def search(self, ctx: TenantContext, query: str, limit: int = 5) -> list[MemoryItem]: ...
    async def list(self, ctx: TenantContext, limit: int = 100) -> list[MemoryItem]: ...
    async def update(self, ctx: TenantContext, memory_id: str, content: str) -> MemoryItem | None: ...
    async def delete(self, ctx: TenantContext, memory_id: str) -> bool: ...


class AuditRepository(Protocol):
    async def record(self, event: AuditEvent) -> None: ...
    async def list(self, ctx: TenantContext, action: str | None = None, limit: int = 100) -> list[AuditEvent]: ...


class DirectoryRepository(Protocol):
    """Tenants and users (admin/bootstrap surface; not exposed to agents)."""

    async def upsert_tenant(self, tenant: Tenant) -> None: ...
    async def upsert_user(self, user: User) -> None: ...
    async def get_tenant(self, tenant_id: str) -> Tenant | None: ...
