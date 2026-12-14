"""Human approval endpoints: list pending, approve / edit-and-approve / reject and resume."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from enterprise_assistant.api.dependencies import get_container, get_current_context
from enterprise_assistant.api.routes.chat import to_chat_response
from enterprise_assistant.api.schemas.common import (
    ApprovalDecisionRequest,
    ApprovalDTO,
    ChatResponse,
)
from enterprise_assistant.application.container import AppContainer
from enterprise_assistant.domain.entities import TenantContext

router = APIRouter(prefix="/v1/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalDTO])
async def list_pending(
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> list[ApprovalDTO]:
    reqs = await container.approval_service.list_pending(ctx)
    return [
        ApprovalDTO(
            id=r.id,
            conversation_id=r.conversation_id,
            tool_name=r.tool_name,
            proposed_args=r.proposed_args,
            final_args=r.final_args,
            status=r.status,
            reason=r.reason,
            created_at=r.created_at,
            expires_at=r.expires_at,
            decided_at=r.decided_at,
        )
        for r in reqs
    ]


@router.post("/{approval_id}/decide", response_model=ChatResponse)
async def decide_and_resume(
    approval_id: str,
    body: ApprovalDecisionRequest,
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> ChatResponse:
    result = await container.chat_service.resume_approval(
        ctx,
        approval_id,
        body.action,
        edited_args=body.edited_args,
        reason=body.reason,
    )
    return to_chat_response(result)
