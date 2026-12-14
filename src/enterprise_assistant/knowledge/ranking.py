"""Ranking port and a recency-aware implementation."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from enterprise_assistant.knowledge.retrieval import ScoredChunk

_RECENCY = re.compile(r"\b(latest|newest|recent|current|up[- ]to[- ]date)\b", re.I)


class Ranker(Protocol):
    def rank(self, query: str, results: list[ScoredChunk]) -> list[ScoredChunk]: ...


class RecencyAwareRanker:
    """Score first; when the query asks for the latest/current material, newest first."""

    def rank(self, query: str, results: list[ScoredChunk]) -> list[ScoredChunk]:
        if _RECENCY.search(query):
            return sorted(results, key=lambda s: (s.chunk.metadata.created_at, s.score), reverse=True)
        return sorted(
            results, key=lambda s: (s.score, s.chunk.metadata.created_at), reverse=True
        )
