"""Parsing: raw file -> (metadata, body). ``DocumentParser`` is the extension point for PDF/DOCX."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from enterprise_assistant.domain.entities import AccessLevel, DocumentMetadata, utcnow


@dataclass(frozen=True)
class ParsedDocument:
    metadata: DocumentMetadata
    body: str


class DocumentParser(Protocol):
    def parse(self, raw: str, *, tenant_id: str, fallback_id: str) -> ParsedDocument: ...


class MarkdownFrontMatterParser:
    """``---\\nkey: value\\n---`` front matter followed by markdown.

    ``tenant_id`` is supplied by the *ingestion pipeline* (from the trusted directory it is
    loading), never from file content, so a document cannot claim to belong to another tenant.
    """

    def parse(self, raw: str, *, tenant_id: str, fallback_id: str) -> ParsedDocument:
        fields: dict[str, str] = {}
        body = raw
        if raw.startswith("---"):
            _, _, rest = raw.partition("---")
            header, sep, body = rest.partition("\n---")
            if sep:
                for line in header.strip().splitlines():
                    key, _, value = line.partition(":")
                    fields[key.strip()] = value.strip()
            else:
                body = raw
        created = fields.get("created_at")
        meta = DocumentMetadata(
            document_id=fields.get("document_id", fallback_id),
            tenant_id=tenant_id,
            owner_id=fields.get("owner_id", "system"),
            access_level=AccessLevel(fields.get("access_level", "tenant")),
            source=fields.get("source", ""),
            title=fields.get("title", fallback_id),
            allowed_roles=tuple(r.strip() for r in fields.get("allowed_roles", "").split(",") if r.strip()),
            created_at=datetime.fromisoformat(created) if created else utcnow(),
        )
        return ParsedDocument(metadata=meta, body=body.strip())
