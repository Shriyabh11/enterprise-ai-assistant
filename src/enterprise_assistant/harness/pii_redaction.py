"""PII redaction.

input:   ModelRequest      output: ModelRequest with redacted message text (the model never
         sees the raw values), and ModelResponse unchanged.
failure: FAIL_CLOSED - if redaction itself errors, the model call is refused.
Types are configurable (``EA_PII_REDACTION_TYPES``). Email is NOT redacted by default because
assistants legitimately address people by email; enable it when your policy requires it.
"""

from __future__ import annotations

import re

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from enterprise_assistant.harness.middleware import FailurePolicy, Middleware

PATTERNS: dict[str, re.Pattern[str]] = {
    "credit_card": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "api_key": re.compile(r"\b(?:sk|pk|api|key|token)[-_][A-Za-z0-9_\-]{16,}\b", re.I),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"(?<!\w)\+?\d[\d ()-]{8,}\d\b"),
}


def redact_text(text: str, types: list[str] | tuple[str, ...]) -> str:
    for t in types:
        pat = PATTERNS.get(t)
        if pat is not None:
            text = pat.sub(f"[REDACTED_{t.upper()}]", text)
    return text


def find_pii(text: str, types: list[str] | tuple[str, ...]) -> list[str]:
    return [t for t in types if (p := PATTERNS.get(t)) is not None and p.search(text)]


def _redact_message(m: BaseMessage, types: list[str]) -> BaseMessage:
    if not isinstance(m.content, str):
        return m
    new = redact_text(m.content, types)
    if new == m.content:
        return m
    if isinstance(m, HumanMessage | SystemMessage | ToolMessage | AIMessage):
        return m.model_copy(update={"content": new})
    return m


class PIIRedactionMiddleware(Middleware):
    name = "pii_redaction"
    failure_policy = FailurePolicy.FAIL_CLOSED

    def __init__(self, types: list[str]) -> None:
        self.types = list(types)

    async def wrap_model_call(self, request, call_next):  # type: ignore[no-untyped-def]
        redacted = [_redact_message(m, self.types) for m in request.messages]
        return await call_next(request.evolve(messages=redacted))
