"""Bounded configuration and PostgreSQL owner/idempotency statements."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from agent.chatbot.memory.config import ChatMemorySettings
from agent.chatbot.memory.models import Conversation, Exchange
from backend.database.repositories.chat_summaries import (
    archive_summary,
    find_summary,
    list_summaries,
)


def test_storage_url_is_secret_and_limits_cannot_be_disabled():
    config = ChatMemorySettings(
        _env_file=None, redis_url="redis://:synthetic-password@localhost:6379"
    )
    assert "synthetic-password" not in repr(config)
    for kwargs in [
        {"idle_seconds": 0},
        {"max_turns": 0},
        {"max_bytes": 0},
        {"summary_retention_days": 0},
    ]:
        with pytest.raises(ValidationError):
            ChatMemorySettings(_env_file=None, **kwargs)


@pytest.mark.asyncio
async def test_archive_is_unique_per_owner_and_keeps_summary_and_original_exchanges():
    session = AsyncMock(spec=AsyncSession)
    now = datetime.now(UTC)
    conversation = Conversation(
        id=uuid4(),
        user_id=uuid4(),
        created_at=now,
        updated_at=now,
        exchanges=[
            Exchange(
                request_id=uuid4(),
                question="original-private-question",
                reply={"paragraphs": ["original-private-answer"]},
                occurred_at=now,
            )
        ],
    )
    await archive_summary(session, conversation)
    statements = [
        call.args[0].compile(dialect=postgresql.dialect())
        for call in session.execute.await_args_list
    ]
    assert "FOR UPDATE" in str(statements[0])
    sql = statements[1]
    assert "ON CONFLICT (user_id, conversation_id) DO NOTHING" in str(sql)
    assert "original-private-question" in str(sql.params["exchanges"])
    assert "original-private-answer" in str(sql.params["exchanges"])
    assert "original-private-question" not in sql.params["summary"]
    assert sql.params["user_id"] == conversation.user_id
    assert "DELETE FROM chat_summaries" in str(statements[2])
    assert conversation.user_id in statements[2].params.values()
    assert 10 in statements[2].params.values()
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_history_and_summary_queries_always_bind_the_owner():
    session = AsyncMock(spec=AsyncSession)
    from unittest.mock import MagicMock

    session.scalars.return_value = MagicMock()
    session.scalars.return_value.all.return_value = []
    owner, cid = uuid4(), uuid4()
    await find_summary(session, owner, cid)
    statement = session.scalar.await_args.args[0].compile(dialect=postgresql.dialect())
    assert owner in statement.params.values() and cid in statement.params.values()
    assert "chat_summaries.user_id =" in str(statement)
    await list_summaries(session, owner, before=datetime.now(UTC), before_id=cid)
    statement = session.scalars.await_args.args[0].compile(dialect=postgresql.dialect())
    assert owner in statement.params.values()
    assert "chat_summaries.user_id =" in str(statement)
    assert "ended_at DESC" in str(statement)
