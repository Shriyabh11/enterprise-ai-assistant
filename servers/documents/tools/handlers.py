"""Documents MCP tool handlers. Plain async functions on a small class so they are unit-testable
without MCP transport. Identity comes ONLY from the signed ``ctx_token``."""

from __future__ import annotations

import time
from typing import Any

from enterprise_assistant.domain.entities import (
    AccessLevel,
    DocumentChunk,
    DocumentMetadata,
    new_id,
    utcnow,
)
from enterprise_assistant.domain.tools import ToolRisk
from enterprise_assistant.knowledge.citations import citation_from_chunk
from enterprise_assistant.knowledge.retrieval import AuthorizedRetriever, LexicalVectorStore
from enterprise_assistant.security.tool_gate import ToolGate


class DocumentsToolbox:
    def __init__(self, store: LexicalVectorStore, gate: ToolGate) -> None:
        self._store = store
        self._retriever = AuthorizedRetriever(store)
        self._gate = gate

    async def search_internal_docs(self, ctx_token: str, query: str, limit: int = 5) -> dict[str, Any]:
        ctx = self._gate.authorize(ctx_token, tool_name="search_internal_docs", risk=ToolRisk.READ)
        hits = await self._retriever.search(ctx, query, limit=max(1, min(limit, 10)))
        return {
            "tenant_id": ctx.tenant_id,
            "query": query,
            "results": [
                {**citation_from_chunk(h.chunk, h.score).model_dump(), "created_at": h.chunk.metadata.created_at.isoformat()}
                for h in hits
            ],
        }

    async def get_document(self, ctx_token: str, document_id: str) -> dict[str, Any]:
        ctx = self._gate.authorize(ctx_token, tool_name="get_document", risk=ToolRisk.READ)
        meta, text = await self._retriever.get_document(ctx, document_id)
        return {
            "tenant_id": meta.tenant_id,
            "document_id": meta.document_id,
            "title": meta.title,
            "source": meta.source,
            "access_level": meta.access_level.value,
            "text": text,
        }

    async def create_report(
        self, ctx_token: str, title: str, body: str, approval_token: str = ""
    ) -> dict[str, Any]:
        args = {"title": title, "body": body}
        ctx = self._gate.authorize(
            ctx_token,
            tool_name="create_report",
            risk=ToolRisk.WRITE_INTERNAL,
            approval_token=approval_token,
            args=args,
        )
        meta = DocumentMetadata(
            document_id=new_id("report-"),
            tenant_id=ctx.tenant_id,  # from the verified token, never from arguments
            owner_id=ctx.user_id,
            access_level=AccessLevel.PRIVATE,  # reports start private to their author
            source="report",
            title=title,
            created_at=utcnow(),
        )
        await self._store.add(
            [DocumentChunk(chunk_id=f"{meta.document_id}#0", text=body, metadata=meta)]
        )
        return {"tenant_id": ctx.tenant_id, "document_id": meta.document_id, "title": title, "created_at": time.time()}

    # -- resources (MCP resources have no per-call argument channel, so the token is in the URI)
    async def handbook(self, ctx_token: str) -> str:
        ctx = self._gate.identify(ctx_token)
        _, text = await self._retriever.get_document(ctx, f"{ctx.tenant_id}-handbook")
        return text

    async def knowledge_document(self, ctx_token: str, document_id: str) -> str:
        ctx = self._gate.identify(ctx_token)
        _, text = await self._retriever.get_document(ctx, document_id)
        return text
