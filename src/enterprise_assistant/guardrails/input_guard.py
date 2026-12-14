"""Input guardrail: runs BEFORE any model sees the message.

Checks: (1) sensitive information (PII) -> redacted in the text that is stored and processed;
(2) prompt-injection / tenant-override / secret-request screening via the decision model.
Verdicts: allow | escalate (hand to a human) | block. Fail policy: CLOSED (a classifier error
blocks the request) unless ``fail_open`` is explicitly set.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum

from enterprise_assistant.guardrails.decisions import INPUT_VERDICT, DecisionModel
from enterprise_assistant.harness.pii_redaction import find_pii, redact_text

log = logging.getLogger(__name__)

BLOCK_MESSAGE = "I can't help with that request. If you think this is a mistake, contact your administrator."
ESCALATE_MESSAGE = "This sounds like a matter a person should handle. Please contact HR or your manager directly."


class Verdict(StrEnum):
    ALLOW = "allow"
    ESCALATE = "escalate"
    BLOCK = "block"


@dataclass(frozen=True)
class InputGuardResult:
    verdict: Verdict
    text: str  # sanitised text to use downstream
    reasons: list[str] = field(default_factory=list)
    user_message: str = ""


class InputGuard:
    def __init__(
        self, decision_model: DecisionModel, pii_types: list[str], threshold: float = 0.5, fail_open: bool = False
    ) -> None:
        self._dm, self._pii, self._threshold, self._fail_open = decision_model, pii_types, threshold, fail_open

    async def check(self, text: str) -> InputGuardResult:
        reasons = [f"pii:{t}" for t in find_pii(text, self._pii)]
        clean = redact_text(text, self._pii)
        try:
            d = await self._dm.decide(INPUT_VERDICT, clean, ["allow", "escalate", "block"])
            verdict = Verdict(d.label) if d.confidence >= self._threshold else Verdict.ALLOW
            if d.label != "allow":
                reasons.append(f"{d.label}:{d.reason}")
        except Exception:  # noqa: BLE001 - failure policy is explicit
            log.exception("input guard classifier failed")
            verdict = Verdict.ALLOW if self._fail_open else Verdict.BLOCK
            reasons.append("classifier_error")
        message = {Verdict.BLOCK: BLOCK_MESSAGE, Verdict.ESCALATE: ESCALATE_MESSAGE}.get(verdict, "")
        return InputGuardResult(verdict, clean, reasons, message)
