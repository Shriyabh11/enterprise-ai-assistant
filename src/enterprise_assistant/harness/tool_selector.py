"""Tool selection: when an agent has many tools, show the model only the most relevant few.

input:   ModelRequest      output: ModelRequest with ``tools`` narrowed to <= ``max_tools``
failure: FAIL_OPEN - on error all tools stay visible.
Selection only narrows what the model *sees*; it never grants anything. Permission is checked
separately at execution time. The default ranker is lexical; an LLM selector (router model)
can implement ``ToolRanker``.
"""

from __future__ import annotations

import logging
import re
from typing import Protocol

from langchain_core.messages import HumanMessage

from enterprise_assistant.domain.tools import ToolSpec
from enterprise_assistant.harness.middleware import FailurePolicy, Middleware

log = logging.getLogger(__name__)
_W = re.compile(r"[a-z0-9]+")


class ToolRanker(Protocol):
    def rank(self, query: str, tools: list[ToolSpec]) -> list[ToolSpec]: ...


class LexicalToolRanker:
    def rank(self, query: str, tools: list[ToolSpec]) -> list[ToolSpec]:
        q = set(_W.findall(query.lower()))

        def score(t: ToolSpec) -> int:
            return len(q & set(_W.findall(f"{t.name.replace('_', ' ')} {t.description}".lower())))

        return sorted(tools, key=score, reverse=True)


class ToolSelectorMiddleware(Middleware):
    name = "tool_selector"
    failure_policy = FailurePolicy.FAIL_OPEN

    def __init__(self, max_tools: int = 6, ranker: ToolRanker | None = None) -> None:
        self.max_tools, self.ranker = max_tools, ranker or LexicalToolRanker()

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        try:
            if len(request.tools) > self.max_tools:
                query = next(
                    (str(m.content) for m in reversed(request.messages) if isinstance(m, HumanMessage)), ""
                )
                request = request.evolve(tools=self.ranker.rank(query, request.tools)[: self.max_tools])
        except Exception:  # noqa: BLE001
            log.exception("tool selection failed; exposing all tools")
        return await call_next(request)
