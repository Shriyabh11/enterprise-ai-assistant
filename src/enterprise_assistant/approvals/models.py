"""Approval entities and state machine.

    PENDING ──approve────────▶ APPROVED
       │ ──edit (new args)──▶ EDITED_APPROVED
       │ ──reject───────────▶ REJECTED
       └ ──time passes──────▶ EXPIRED

Only PENDING has outgoing transitions; every other state is terminal.
An approval is bound to (tenant, user, conversation, tool, exact arguments). Editing changes
the bound arguments and therefore the digest; the *final* digest is what gets signed.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from enterprise_assistant.domain.entities import new_id, utcnow
from enterprise_assistant.domain.exceptions import ApprovalStateError


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    EDITED_APPROVED = "edited_approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ApprovalAction(StrEnum):
    APPROVE = "approve"
    EDIT = "edit"
    REJECT = "reject"
    EXPIRE = "expire"


TRANSITIONS: dict[tuple[ApprovalStatus, ApprovalAction], ApprovalStatus] = {
    (ApprovalStatus.PENDING, ApprovalAction.APPROVE): ApprovalStatus.APPROVED,
    (ApprovalStatus.PENDING, ApprovalAction.EDIT): ApprovalStatus.EDITED_APPROVED,
    (ApprovalStatus.PENDING, ApprovalAction.REJECT): ApprovalStatus.REJECTED,
    (ApprovalStatus.PENDING, ApprovalAction.EXPIRE): ApprovalStatus.EXPIRED,
}


def next_status(current: ApprovalStatus, action: ApprovalAction) -> ApprovalStatus:
    try:
        return TRANSITIONS[(current, action)]
    except KeyError:
        raise ApprovalStateError(f"cannot {action.value} an approval that is {current.value}") from None


class ApprovalRequest(BaseModel):
    id: str = Field(default_factory=lambda: new_id("apr_"))
    tenant_id: str
    user_id: str
    conversation_id: str
    tool_call_id: str  # idempotency key within the conversation
    tool_name: str
    proposed_args: dict[str, Any]
    args_digest: str
    final_args: dict[str, Any] | None = None  # set on approve / edit
    status: ApprovalStatus = ApprovalStatus.PENDING
    decided_by: str | None = None
    reason: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    decided_at: datetime | None = None

    @property
    def is_approved(self) -> bool:
        return self.status in {ApprovalStatus.APPROVED, ApprovalStatus.EDITED_APPROVED}
