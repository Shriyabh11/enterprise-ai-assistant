"""Citations: structured provenance returned with every knowledge answer."""

from __future__ import annotations

from pydantic import BaseModel

from enterprise_assistant.domain.entities import DocumentChunk


class Citation(BaseModel):
    document_id: str
    tenant_id: str
    title: str
    chunk_id: str = ""
    source: str = ""
    snippet: str = ""
    score: float = 0.0


def citation_from_chunk(chunk: DocumentChunk, score: float = 0.0, snippet_chars: int = 240) -> Citation:
    m = chunk.metadata
    return Citation(
        document_id=m.document_id,
        tenant_id=m.tenant_id,
        title=m.title,
        chunk_id=chunk.chunk_id,
        source=m.source,
        snippet=chunk.text[:snippet_chars],
        score=round(score, 3),
    )
