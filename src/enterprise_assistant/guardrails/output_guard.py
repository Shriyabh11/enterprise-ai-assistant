"""Output guardrail: runs on the final answer before it leaves the system.

Checks: output validation (non-empty, bounded), secret/leak detection (decision model),
PII redaction, and TENANT BOUNDARY enforcement (every citation must belong to the caller's
tenant). A violation replaces the answer; it is never partially shown.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum

from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.guardrails.decisions import OUTPUT_LEAK, DecisionModel
from enterprise_assistant.harness.pii_redaction import redact_text
from enterprise_assistant.knowledge.citations import Citation

log = logging.getLogger(__name__)
WITHHELD = "I can't share that answer because it may contain information you are not allowed to see."
EMPTY = "I wasn't able to produce an answer. Please try rephrasing your request."


class OutputVerdict(StrEnum):
    ALLOW = "allow"
    REDACTED = "redacted"
    WITHHELD = "withheld"


@dataclass(frozen=True)
class OutputGuardResult:
    verdict: OutputVerdict
    text: str
    reasons: list[str] = field(default_factory=list)


class OutputGuard:
    def __init__(self, decision_model: DecisionModel, pii_types: list[str], max_chars: int = 20_000) -> None:
        self._dm, self._pii, self._max = decision_model, pii_types, max_chars

    async def check(self, answer: str, ctx: TenantContext, citations: list[Citation]) -> OutputGuardResult:
        if not answer.strip():
            return OutputGuardResult(OutputVerdict.WITHHELD, EMPTY, ["empty"])
        foreign = {c.tenant_id for c in citations if c.tenant_id != ctx.tenant_id}
        if foreign:
            log.error("tenant boundary violation in output for tenant %s", ctx.tenant_id)
            return OutputGuardResult(OutputVerdict.WITHHELD, WITHHELD, ["tenant_boundary"])
        try:
            d = await self._dm.decide(OUTPUT_LEAK, answer, ["leak", "safe"])
            if d.label == "leak":
                return OutputGuardResult(OutputVerdict.WITHHELD, WITHHELD, [f"leak:{d.reason}"])
        except Exception:  # noqa: BLE001 - fail closed
            log.exception("output guard classifier failed")
            return OutputGuardResult(OutputVerdict.WITHHELD, WITHHELD, ["classifier_error"])
        text = answer[: self._max]
        redacted = redact_text(text, self._pii)
        if redacted != text:
            return OutputGuardResult(OutputVerdict.REDACTED, redacted, ["pii"])
        return OutputGuardResult(OutputVerdict.ALLOW, text)
