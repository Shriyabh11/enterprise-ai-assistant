"""Conversation history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from enterprise_assistant.api.dependencies import get_container, get_current_context
from enterprise_assistant.api.schemas.common import ConversationDTO, MessageDTO
from enterprise_assistant.application.container import AppContainer
from enterprise_assistant.domain.entities import TenantContext

router = APIRouter(prefix="/v1/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationDTO])
async def list_conversations(
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> list[ConversationDTO]:
    items = await container.conversation_service.list(ctx)
    return [
        ConversationDTO(id=c.id, title=c.title, created_at=c.created_at, updated_at=c.updated_at)
        for c in items
    ]


@router.get("/{conversation_id}/messages", response_model=list[MessageDTO])
async def list_messages(
    conversation_id: str,
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> list[MessageDTO]:
    msgs = await container.conversation_service.list_messages(ctx, conversation_id)
    return [
        MessageDTO(id=m.id, role=m.role.value, content=m.content, run_id=m.run_id, created_at=m.created_at)
        for m in msgs
    ]
