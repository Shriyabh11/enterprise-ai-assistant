"""Chat endpoints (synchronous JSON + SSE streaming). No business logic here."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from enterprise_assistant.api.dependencies import get_container, get_current_context
from enterprise_assistant.api.schemas.common import (
    ChatRequest,
    ChatResponse,
    CitationDTO,
    PendingApprovalDTO,
)
from enterprise_assistant.application.container import AppContainer
from enterprise_assistant.application.services.chat_service import ChatResult
from enterprise_assistant.domain.entities import TenantContext

router = APIRouter(prefix="/v1/chat", tags=["chat"])


def to_chat_response(r: ChatResult) -> ChatResponse:
    return ChatResponse(
        conversation_id=r.conversation_id,
        run_id=r.run_id,
        status=r.status,
        answer=r.answer,
        citations=[
            CitationDTO(
                document_id=c.document_id,
                title=c.title,
                source=c.source,
                snippet=c.snippet,
                score=c.score,
            )
            for c in r.citations
        ],
        pending_approval=(
            PendingApprovalDTO(
                approval_id=r.pending_approval.approval_id,
                tool_name=r.pending_approval.tool_name,
                proposed_args=r.pending_approval.proposed_args,
                risk=r.pending_approval.risk,
            )
            if r.pending_approval
            else None
        ),
        budget=r.budget,
    )


@router.post("", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> ChatResponse:
    result = await container.chat_service.send_message(
        ctx, body.message, conversation_id=body.conversation_id
    )
    return to_chat_response(result)


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> StreamingResponse:
    async def event_gen():
        async for ev in container.chat_service.stream_message(
            ctx, body.message, conversation_id=body.conversation_id
        ):
            yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'])}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")
