"""Chunking and embedding ports.

Only the paragraph chunker is implemented. ``Embedder`` is an interface for the future dense
retrieval stage; no embedding model is wired in this scaffold.
"""

from __future__ import annotations

from typing import Protocol

from enterprise_assistant.domain.entities import DocumentChunk
from enterprise_assistant.knowledge.parsing import ParsedDocument


class Chunker(Protocol):
    def chunk(self, doc: ParsedDocument) -> list[DocumentChunk]: ...


class Embedder(Protocol):
    """FUTURE: produce dense vectors. Implementations must be tenant-agnostic; isolation is
    enforced by the vector store partitioning/filtering, never by the embedder."""

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class ParagraphChunker:
    def __init__(self, max_chars: int = 700) -> None:
        self._max = max_chars

    def chunk(self, doc: ParsedDocument) -> list[DocumentChunk]:
        pieces: list[str] = []
        current = ""
        for para in (p.strip() for p in doc.body.split("\n\n")):
            if not para:
                continue
            if current and len(current) + len(para) + 2 > self._max:
                pieces.append(current)
                current = para
            else:
                current = f"{current}\n\n{para}".strip()
        if current:
            pieces.append(current)
        meta = doc.metadata
        return [
            DocumentChunk(chunk_id=f"{meta.document_id}#{i}", text=text, metadata=meta)
            for i, text in enumerate(pieces)
        ]
