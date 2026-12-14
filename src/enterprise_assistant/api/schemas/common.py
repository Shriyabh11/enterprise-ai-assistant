"""API request/response schemas.

Security invariant: request bodies NEVER accept ``tenant_id`` or ``user_id``; identity is
derived exclusively from the authenticated credential.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from enterprise_assistant.approvals.models import ApprovalAction, ApprovalStatus


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = Field(default=None, max_length=64)


class CitationDTO(BaseModel):
    document_id: str
    title: str
    source: str = ""
    snippet: str = ""
    score: float = 0.0


class PendingApprovalDTO(BaseModel):
    approval_id: str
    tool_name: str
    proposed_args: dict[str, Any]
    risk: str


class ChatResponse(BaseModel):
    conversation_id: str
    run_id: str
    status: str
    answer: str
    citations: list[CitationDTO] = Field(default_factory=list)
    pending_approval: PendingApprovalDTO | None = None
    budget: dict[str, float | int] = Field(default_factory=dict)


class ConversationDTO(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageDTO(BaseModel):
    id: str
    role: str
    content: str
    run_id: str | None = None
    created_at: datetime


class ApprovalDecisionRequest(BaseModel):
    action: ApprovalAction
    edited_args: dict[str, Any] | None = None
    reason: str = Field(default="", max_length=500)


class ApprovalDTO(BaseModel):
    id: str
    conversation_id: str
    tool_name: str
    proposed_args: dict[str, Any]
    final_args: dict[str, Any] | None = None
    status: ApprovalStatus
    reason: str = ""
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None = None


class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=1000)


class MemoryDTO(BaseModel):
    id: str
    content: str
    created_at: datetime
    updated_at: datetime
