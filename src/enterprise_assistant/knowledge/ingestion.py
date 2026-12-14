"""Ingestion pipeline: parse -> chunk -> (embed) -> store.

Tenant identity comes from the directory layout ``<root>/<tenant_id>/*.md``, i.e. from the
operator, never from document content.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from enterprise_assistant.knowledge.chunking import Chunker, Embedder, ParagraphChunker
from enterprise_assistant.knowledge.parsing import DocumentParser, MarkdownFrontMatterParser
from enterprise_assistant.knowledge.retrieval import LexicalVectorStore, VectorStore


class IngestionPipeline:
    def __init__(
        self,
        store: VectorStore,
        parser: DocumentParser | None = None,
        chunker: Chunker | None = None,
        embedder: Embedder | None = None,
    ) -> None:
        self._store = store
        self._parser = parser or MarkdownFrontMatterParser()
        self._chunker = chunker or ParagraphChunker()
        self._embedder = embedder

    async def ingest_text(self, raw: str, *, tenant_id: str, fallback_id: str) -> int:
        parsed = self._parser.parse(raw, tenant_id=tenant_id, fallback_id=fallback_id)
        chunks = self._chunker.chunk(parsed)
        if self._embedder is not None:
            vectors = await self._embedder.embed([c.text for c in chunks])
            chunks = [c.model_copy(update={"embedding": v}) for c, v in zip(chunks, vectors, strict=True)]
        await self._store.add(chunks)
        return len(chunks)

    async def ingest_directory(self, root: Path) -> dict[str, int]:
        """Returns chunks ingested per tenant."""
        counts: dict[str, int] = {}
        if not root.exists():
            return counts
        for tenant_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            for path in sorted(tenant_dir.glob("*.md")):
                n = await self.ingest_text(
                    path.read_text(encoding="utf-8-sig"),
                    tenant_id=tenant_dir.name,
                    fallback_id=f"{tenant_dir.name}-{path.stem}",
                )
                counts[tenant_dir.name] = counts.get(tenant_dir.name, 0) + n
        return counts


async def load_sample_store(root: Path) -> LexicalVectorStore:
    store = LexicalVectorStore()
    await IngestionPipeline(store).ingest_directory(root)
    return store


def load_sample_store_sync(root: Path) -> LexicalVectorStore:
    """For synchronous server bootstrap; safe to call even when an event loop is running."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, load_sample_store(root)).result()
