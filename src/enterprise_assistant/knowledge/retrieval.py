"""Vector-store port, a lexical in-memory adapter, and the authorizing retriever.

Isolation design (defence in depth):

1. ``VectorStore.search`` REQUIRES ``tenant_id`` (keyword-only). There is no "search all
   tenants" call. The in-memory adapter stores chunks in per-tenant partitions, so a
   cross-tenant hit is structurally impossible; a FAISS/pgvector adapter must apply the same
   mandatory metadata filter *inside* the query (pre-filter), not after top-k.
2. ``AuthorizedRetriever`` then re-checks every candidate with ``can_read_document``
   (owner/role/access level). Similarity never grants access.
3. Not-found and not-authorised are indistinguishable to callers.

``LexicalVectorStore`` scores by token overlap. It is a stand-in so the retrieval *architecture*
(filtering, ranking, citations) is exercised offline; it is not semantic search.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from enterprise_assistant.domain.entities import DocumentChunk, DocumentMetadata, TenantContext
from enterprise_assistant.domain.exceptions import NotFoundError
from enterprise_assistant.knowledge.ranking import Ranker, RecencyAwareRanker
from enterprise_assistant.security.access_control import can_read_document

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    ["the", "a", "an", "of", "to", "for", "and", "or", "in", "on", "is", "are", "what", "our", "us", "we", "how", "do", "does", "about", "latest", "find", "internal", "document", "documents", "me", "my", "with", "from", "that", "this"]
)


def tokenize(text: str) -> list[str]:
    return [t for t in _WORD.findall(text.lower()) if t not in _STOP]


@dataclass(frozen=True)
class ScoredChunk:
    chunk: DocumentChunk
    score: float


class VectorStore(Protocol):
    async def add(self, chunks: list[DocumentChunk]) -> None: ...

    async def search(self, query: str, *, tenant_id: str, limit: int = 20) -> list[ScoredChunk]: ...

    async def get_chunks(self, document_id: str, *, tenant_id: str) -> list[DocumentChunk]: ...

    async def list_metadata(self, *, tenant_id: str) -> list[DocumentMetadata]: ...


class LexicalVectorStore:
    def __init__(self) -> None:
        self._by_tenant: dict[str, list[DocumentChunk]] = {}

    async def add(self, chunks: list[DocumentChunk]) -> None:
        for c in chunks:
            self._by_tenant.setdefault(c.metadata.tenant_id, []).append(c)

    async def search(self, query: str, *, tenant_id: str, limit: int = 20) -> list[ScoredChunk]:
        q = set(tokenize(query))
        if not q:
            return []
        scored = []
        for c in self._by_tenant.get(tenant_id, []):  # partition = mandatory tenant filter
            tokens = set(tokenize(c.text + " " + c.metadata.title))
            overlap = len(q & tokens)
            if overlap:
                scored.append(ScoredChunk(c, overlap / len(q)))
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:limit]

    async def get_chunks(self, document_id: str, *, tenant_id: str) -> list[DocumentChunk]:
        return [
            c
            for c in self._by_tenant.get(tenant_id, [])
            if c.metadata.document_id == document_id
        ]

    async def list_metadata(self, *, tenant_id: str) -> list[DocumentMetadata]:
        unique = {c.metadata.document_id: c.metadata for c in self._by_tenant.get(tenant_id, [])}
        return list(unique.values())

    async def count(self, tenant_id: str) -> int:
        return len(self._by_tenant.get(tenant_id, []))


class AuthorizedRetriever:
    def __init__(self, store: VectorStore, ranker: Ranker | None = None) -> None:
        self._store = store
        self._ranker = ranker or RecencyAwareRanker()

    async def search(self, ctx: TenantContext, query: str, limit: int = 5) -> list[ScoredChunk]:
        candidates = await self._store.search(query, tenant_id=ctx.tenant_id, limit=limit * 6)
        allowed = [s for s in candidates if can_read_document(ctx, s.chunk.metadata)]
        return self._ranker.rank(query, allowed)[:limit]

    async def get_document(self, ctx: TenantContext, document_id: str) -> tuple[DocumentMetadata, str]:
        chunks = await self._store.get_chunks(document_id, tenant_id=ctx.tenant_id)
        if not chunks or not can_read_document(ctx, chunks[0].metadata):
            raise NotFoundError(f"document {document_id!r} not found")
        ordered = sorted(chunks, key=lambda c: c.chunk_id)
        return chunks[0].metadata, "\n\n".join(c.text for c in ordered)

    async def list_documents(self, ctx: TenantContext) -> list[DocumentMetadata]:
        metas = await self._store.list_metadata(tenant_id=ctx.tenant_id)
        return sorted((m for m in metas if can_read_document(ctx, m)), key=lambda m: m.document_id)


def assemble_context(results: list[ScoredChunk]) -> str:
    """Numbered context block for prompts; numbers match citation order."""
    return "\n\n".join(f"[{i}] ({r.chunk.metadata.title}) {r.chunk.text}" for i, r in enumerate(results, 1))
