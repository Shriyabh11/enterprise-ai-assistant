"""Conversation repository. Conversations are private to (tenant, user)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from enterprise_assistant.domain.entities import (
    Conversation,
    Message,
    MessageRole,
    TenantContext,
    utcnow,
)
from enterprise_assistant.domain.exceptions import NotFoundError
from enterprise_assistant.infrastructure.database.models import ConversationRow, MessageRow


def _conv(r: ConversationRow) -> Conversation:
    return Conversation(
        id=r.id, tenant_id=r.tenant_id, user_id=r.user_id, title=r.title,
        created_at=r.created_at, updated_at=r.updated_at,
    )


def _msg(r: MessageRow) -> Message:
    return Message(
        id=r.id, tenant_id=r.tenant_id, conversation_id=r.conversation_id, role=MessageRole(r.role),
        content=r.content, run_id=r.run_id, created_at=r.created_at,
    )


class SqlConversationRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def create(self, c: Conversation) -> Conversation:
        async with self._sessions() as s, s.begin():
            s.add(ConversationRow(**c.model_dump()))
        return c

    async def get(self, ctx: TenantContext, conversation_id: str) -> Conversation | None:
        async with self._sessions() as s:
            row = (
                await s.execute(
                    select(ConversationRow).where(
                        ConversationRow.tenant_id == ctx.tenant_id,
                        ConversationRow.user_id == ctx.user_id,
                        ConversationRow.id == conversation_id,
                    )
                )
            ).scalar_one_or_none()
        return _conv(row) if row else None

    async def list(self, ctx: TenantContext, limit: int = 50) -> list[Conversation]:
        async with self._sessions() as s:
            rows = (
                await s.execute(
                    select(ConversationRow)
                    .where(ConversationRow.tenant_id == ctx.tenant_id, ConversationRow.user_id == ctx.user_id)
                    .order_by(ConversationRow.updated_at.desc())
                    .limit(limit)
                )
            ).scalars()
            return [_conv(r) for r in rows]

    async def add_message(self, ctx: TenantContext, message: Message) -> Message:
        if message.tenant_id != ctx.tenant_id:
            raise NotFoundError("conversation not found")
        async with self._sessions() as s, s.begin():
            owner = (
                await s.execute(
                    select(ConversationRow).where(
                        ConversationRow.tenant_id == ctx.tenant_id,
                        ConversationRow.user_id == ctx.user_id,
                        ConversationRow.id == message.conversation_id,
                    )
                )
            ).scalar_one_or_none()
            if owner is None:
                raise NotFoundError("conversation not found")
            s.add(MessageRow(**{**message.model_dump(), "role": message.role.value}))
            owner.updated_at = utcnow()
            if not owner.title and message.role == MessageRole.USER:
                owner.title = message.content[:80]
        return message

    async def list_messages(self, ctx: TenantContext, conversation_id: str, limit: int = 200) -> list[Message]:
        async with self._sessions() as s:
            owner = (
                await s.execute(
                    select(ConversationRow.id).where(
                        ConversationRow.tenant_id == ctx.tenant_id,
                        ConversationRow.user_id == ctx.user_id,
                        ConversationRow.id == conversation_id,
                    )
                )
            ).scalar_one_or_none()
            if owner is None:
                raise NotFoundError("conversation not found")
            rows = (
                await s.execute(
                    select(MessageRow)
                    .where(MessageRow.tenant_id == ctx.tenant_id, MessageRow.conversation_id == conversation_id)
                    .order_by(MessageRow.created_at, MessageRow.id)
                    .limit(limit)
                )
            ).scalars()
            return [_msg(r) for r in rows]
