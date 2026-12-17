"""Conversation lifecycle. Redis is authoritative for active state and replay IDs."""

from datetime import datetime, timedelta
from uuid import UUID

from agent.chatbot.data.models import QuestionPlan
from agent.chatbot.memory.models import Conversation, Exchange
from agent.chatbot.memory.redis_store import (
    ConversationConflict,
    ConversationLimit,
    ConversationMissing,
    RedisConversations,
)


class ConversationService:
    def __init__(self, store: RedisConversations) -> None:
        self.store = store

    async def current(self, user_id: UUID, now: datetime) -> Conversation | None:
        found = await self.store.current(user_id)
        if found is None:
            return None
        conversation, raw = found
        if conversation.state != "active":
            return None
        if self.expired(conversation, now):
            await self.close(conversation, raw, now)
            return None
        return conversation

    def expired(self, conversation: Conversation, now: datetime) -> bool:
        return now >= conversation.updated_at + timedelta(seconds=self.store.settings.idle_seconds)

    async def prepare(
        self,
        user_id: UUID,
        conversation_id: UUID,
        now: datetime,
        context: QuestionPlan | None = None,
        resumed_from: UUID | None = None,
    ) -> tuple[Conversation, str]:
        found = await self.store.load(user_id, conversation_id)
        if found:
            return found
        current = await self.store.current(user_id)
        if current and current[0].id != conversation_id:
            if current[0].state == "active" and self.expired(current[0], now):
                await self.close(*current, now)
            else:
                raise ConversationConflict
        conversation = Conversation(
            id=conversation_id,
            user_id=user_id,
            created_at=now,
            updated_at=now,
            context=context,
            resumed_from=resumed_from,
        )
        await self.store.save(
            conversation, "", due_at=now.timestamp() + self.store.settings.idle_seconds
        )
        return conversation, conversation.model_dump_json()

    async def append(
        self,
        conversation: Conversation,
        raw: str,
        exchange: Exchange,
        now: datetime,
        context: QuestionPlan | None,
    ) -> Conversation:
        if conversation.state != "active":
            raise ConversationConflict
        if raw and self.expired(conversation, now):
            await self.close(conversation, raw, now)
            raise ConversationConflict
        if len(conversation.exchanges) >= self.store.settings.max_turns:
            raise ConversationLimit
        updated = conversation.model_copy(deep=True)
        updated.exchanges.append(exchange)
        updated.updated_at = now
        if context and context.topic not in ("faq", "action", "refusal"):
            updated.context = context
        try:
            await self.store.save(
                updated, raw, due_at=now.timestamp() + self.store.settings.idle_seconds
            )
        except ConversationConflict:
            latest = await self.store.load(conversation.user_id, conversation.id)
            replay = latest[0].replay(exchange.request_id) if latest else None
            if latest and replay and replay.fingerprint == exchange.fingerprint:
                return latest[0]
            raise
        return updated

    async def close(self, conversation: Conversation, raw: str, now: datetime) -> None:
        if conversation.state != "active":
            return
        closed = conversation.model_copy(update={"state": "closing"})
        await self.store.save(closed, raw, due_at=now.timestamp())

    async def end(self, user_id: UUID, conversation_id: UUID, now: datetime) -> None:
        found = await self.store.load(user_id, conversation_id)
        if found is None:
            raise ConversationMissing
        await self.close(*found, now)
