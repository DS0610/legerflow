"""Idempotent owner-scoped archives, capped at the latest ten conversations."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from agent.chatbot.memory.models import Conversation
from agent.chatbot.memory.summary import ConversationSummary, summarize
from backend.database.models import ChatSummary, User

MAX_ARCHIVES = 10


async def archive_summary(
    session: AsyncSession,
    conversation: Conversation,
    summary: ConversationSummary | None = None,
    *,
    summary_model: str | None = None,
) -> None:
    summary = summary if summary is not None else summarize(conversation)
    # Serialize insert + trim for this owner across multiple API/worker processes.
    await session.execute(select(User.id).where(User.id == conversation.user_id).with_for_update())
    statement = (
        insert(ChatSummary)
        .values(
            user_id=conversation.user_id,
            conversation_id=conversation.id,
            title=summary.title,
            summary=summary.summary,
            topics=summary.topics,
            periods=summary.periods,
            context=summary.context,
            exchanges=[
                {
                    "request_id": str(turn.request_id),
                    "question": turn.question,
                    "reply": turn.reply,
                    "occurred_at": turn.occurred_at.isoformat(),
                }
                for turn in conversation.exchanges
            ],
            summary_model=summary_model,
            turn_count=summary.turn_count,
            created_at=conversation.created_at,
            ended_at=conversation.updated_at,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "conversation_id"])
    )
    await session.execute(statement)
    await trim_summaries(session, conversation.user_id)


async def trim_summaries(session: AsyncSession, user_id: UUID) -> None:
    newest = (
        select(ChatSummary.conversation_id)
        .where(ChatSummary.user_id == user_id)
        .order_by(ChatSummary.ended_at.desc(), ChatSummary.conversation_id.desc())
        .limit(MAX_ARCHIVES)
    )
    await session.execute(
        delete(ChatSummary).where(
            ChatSummary.user_id == user_id,
            ChatSummary.conversation_id.not_in(newest),
        )
    )


async def find_summary(
    session: AsyncSession, user_id: UUID, conversation_id: UUID
) -> ChatSummary | None:
    return await session.scalar(
        select(ChatSummary).where(
            ChatSummary.user_id == user_id,
            ChatSummary.conversation_id == conversation_id,
        )
    )


async def list_summaries(
    session: AsyncSession,
    user_id: UUID,
    *,
    before: datetime | None = None,
    before_id: UUID | None = None,
    limit: int = MAX_ARCHIVES,
) -> list[ChatSummary]:
    query = (
        select(ChatSummary)
        .where(ChatSummary.user_id == user_id)
        .options(
            load_only(
                ChatSummary.user_id,
                ChatSummary.conversation_id,
                ChatSummary.title,
                ChatSummary.ended_at,
                ChatSummary.saved_at,
            )
        )
    )
    if before is not None and before_id is not None:
        from sqlalchemy import tuple_

        query = query.where(
            tuple_(ChatSummary.ended_at, ChatSummary.conversation_id) < (before, before_id)
        )
    return list(
        (
            await session.scalars(
                query.order_by(
                    ChatSummary.ended_at.desc(), ChatSummary.conversation_id.desc()
                ).limit(min(limit, MAX_ARCHIVES))
            )
        ).all()
    )


async def purge_summaries(session: AsyncSession, before: datetime) -> None:
    await session.execute(delete(ChatSummary).where(ChatSummary.ended_at < before))
