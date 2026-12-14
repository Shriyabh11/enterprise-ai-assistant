"""Conversation service: tenant- and user-scoped conversation lifecycle."""

from __future__ import annotations

from enterprise_assistant.domain.entities import Conversation, Message, MessageRole, TenantContext
from enterprise_assistant.domain.exceptions import NotFoundError
from enterprise_assistant.domain.interfaces import ConversationRepository


class ConversationService:
    def __init__(self, repo: ConversationRepository) -> None:
        self._repo = repo

    async def get_or_create(self, ctx: TenantContext, conversation_id: str | None = None) -> Conversation:
        if conversation_id:
            existing = await self._repo.get(ctx, conversation_id)
            if existing is None:
                raise NotFoundError(f"conversation {conversation_id!r} not found")
            return existing
        conv = Conversation(tenant_id=ctx.tenant_id, user_id=ctx.user_id)
        return await self._repo.create(conv)

    async def get(self, ctx: TenantContext, conversation_id: str) -> Conversation:
        conv = await self._repo.get(ctx, conversation_id)
        if conv is None:
            raise NotFoundError(f"conversation {conversation_id!r} not found")
        return conv

    async def list(self, ctx: TenantContext, limit: int = 50) -> list[Conversation]:
        return await self._repo.list(ctx, limit=limit)

    async def list_messages(self, ctx: TenantContext, conversation_id: str) -> list[Message]:
        return await self._repo.list_messages(ctx, conversation_id)

    async def record_message(
        self, ctx: TenantContext, conversation_id: str, role: MessageRole, content: str, run_id: str | None = None
    ) -> Message:
        msg = Message(
            tenant_id=ctx.tenant_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            run_id=run_id,
        )
        return await self._repo.add_message(ctx, msg)
