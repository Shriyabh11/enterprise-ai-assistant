"""Tenant, user-context, and knowledge retrieval application services."""

from __future__ import annotations

from enterprise_assistant.domain.entities import DocumentMetadata, Tenant, TenantContext
from enterprise_assistant.domain.exceptions import NotFoundError
from enterprise_assistant.domain.interfaces import DirectoryRepository
from enterprise_assistant.knowledge.citations import Citation, citation_from_chunk
from enterprise_assistant.knowledge.retrieval import AuthorizedRetriever


class TenantService:
    def __init__(self, directory: DirectoryRepository) -> None:
        self._directory = directory

    async def get_tenant(self, tenant_id: str) -> Tenant:
        t = await self._directory.get_tenant(tenant_id)
        if t is None:
            raise NotFoundError(f"tenant {tenant_id!r} not found")
        return t


class UserContextService:
    def describe(self, ctx: TenantContext) -> dict[str, object]:
        return {
            "tenant_id": ctx.tenant_id,
            "user_id": ctx.user_id,
            "roles": list(ctx.roles),
            "display_name": ctx.display_name,
            "can_mutate": ctx.can_mutate,
        }


class KnowledgeService:
    def __init__(self, retriever: AuthorizedRetriever) -> None:
        self._retriever = retriever

    async def search(self, ctx: TenantContext, query: str, limit: int = 5) -> list[Citation]:
        hits = await self._retriever.search(ctx, query, limit=limit)
        return [citation_from_chunk(h.chunk, h.score) for h in hits]

    async def list_accessible(self, ctx: TenantContext) -> list[DocumentMetadata]:
        return await self._retriever.list_documents(ctx)
