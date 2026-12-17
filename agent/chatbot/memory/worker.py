"""Archive due sessions before allowing Redis expiry. Safe for multiple API workers."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from agent.chatbot.memory.redis_store import ConversationConflict, RedisConversations
from agent.chatbot.memory.service import ConversationService
from agent.chatbot.memory.summary import summarize_dialogue
from backend.api.integrations.llm import OllamaClient
from backend.database.repositories.chat_summaries import archive_summary, purge_summaries
from backend.database.session import Database

logger = logging.getLogger(__name__)


async def archive_due(
    store: RedisConversations,
    database: Database,
    now: datetime,
    llm: OllamaClient | None = None,
) -> int:
    archived = 0
    for user_id, conversation_id in await store.due(now.timestamp()):
        try:
            found = await store.load(user_id, conversation_id)
            if not found:
                continue
            conversation, raw = found
            if conversation.state == "active":
                service = ConversationService(store)
                if not service.expired(conversation, now):
                    continue
                await service.close(conversation, raw, now)
                # Freeze succeeded: append CAS operations now fail.
                found = await store.load(user_id, conversation_id)
                if not found:
                    continue
                conversation, raw = found
            if conversation.state != "closing":
                continue
            if conversation.exchanges:
                summary, model = await summarize_dialogue(conversation, llm)
                async with database.session() as session:
                    await archive_summary(session, conversation, summary, summary_model=model)
                    await session.commit()
            # A crash here safely replays ON CONFLICT DO NOTHING before acknowledging.
            saved = conversation.model_copy(update={"state": "archived"})
            await store.save(saved, raw, due_at=now.timestamp())
            archived += 1
        except ConversationConflict:
            continue
        except Exception:
            # Do not log exception strings/URLs, questions, answers, or account information.
            logger.warning("Chat summary archive failed; transcript retained for retry")
            try:
                retry = await store.load(user_id, conversation_id)
                if retry and retry[0].state == "closing":
                    await store.save(retry[0], retry[1], due_at=now.timestamp() + 60)
            except Exception:
                pass  # The durable due entry remains available after connectivity recovers.
    return archived


async def run_worker(
    store: RedisConversations,
    database: Database,
    llm: OllamaClient | None = None,
    wake: asyncio.Event | None = None,
) -> None:
    next_cleanup = datetime.min.replace(tzinfo=UTC)
    while True:
        if wake is not None:
            wake.clear()
        try:
            now = datetime.now(UTC)
            await archive_due(store, database, now, llm)
            if now >= next_cleanup:
                async with database.session() as session:
                    await purge_summaries(
                        session, now - timedelta(days=store.settings.summary_retention_days)
                    )
                    await session.commit()
                next_cleanup = now + timedelta(hours=24)
        except Exception:
            logger.warning("Chat archive worker unavailable; retrying without expiring transcripts")
        if wake is None:
            await asyncio.sleep(store.settings.worker_interval_seconds)
        else:
            try:
                await asyncio.wait_for(wake.wait(), timeout=store.settings.worker_interval_seconds)
            except TimeoutError:
                pass
