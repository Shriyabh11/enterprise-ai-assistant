"""Conversation summarisation.

When history grows past ``trigger`` messages, older messages are replaced by one summary
message and the newest ``keep`` messages are retained verbatim. The summariser is a port:
the default ``ExtractiveSummarizer`` is deterministic and offline; an LLM summariser (using the
small router model) can implement the same protocol.

input:   ModelRequest      output: ModelRequest with compacted history
failure: FAIL_OPEN - on error the full history is used (the budget middleware still bounds it).
Tool-call/tool-result pairs are never split: the cut point moves back to a non-ToolMessage.
"""

from __future__ import annotations

import logging
from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from enterprise_assistant.harness.middleware import FailurePolicy, Middleware

log = logging.getLogger(__name__)


class Summarizer(Protocol):
    async def summarize(self, messages: list[BaseMessage]) -> str: ...


class ExtractiveSummarizer:
    async def summarize(self, messages: list[BaseMessage]) -> str:
        lines = []
        for m in messages:
            text = m.content if isinstance(m.content, str) else str(m.content)
            if isinstance(m, HumanMessage):
                lines.append(f"user asked: {text[:120]}")
            elif isinstance(m, AIMessage) and text:
                lines.append(f"assistant said: {text[:120]}")
        return "Summary of earlier conversation: " + " | ".join(lines[-12:])


class SummarizationMiddleware(Middleware):
    name = "summarization"
    failure_policy = FailurePolicy.FAIL_OPEN

    def __init__(self, summarizer: Summarizer | None = None, trigger: int = 30, keep: int = 8) -> None:
        self.summarizer = summarizer or ExtractiveSummarizer()
        self.trigger, self.keep = trigger, keep

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        try:
            body = [m for m in request.messages if not isinstance(m, SystemMessage)]
            if len(body) > self.trigger:
                cut = len(body) - self.keep
                while cut > 0 and isinstance(body[cut], ToolMessage):
                    cut -= 1  # keep tool results with the AI message that requested them
                if cut > 0:
                    summary = await self.summarizer.summarize(body[:cut])
                    system = [m for m in request.messages if isinstance(m, SystemMessage)]
                    request = request.evolve(
                        messages=[*system, SystemMessage(content=summary), *body[cut:]]
                    )
        except Exception:  # noqa: BLE001
            log.exception("summarization failed; using full history")
        return await call_next(request)
