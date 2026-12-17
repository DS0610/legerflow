"""Lifecycle, concurrency, fail-before-expiry and exact replay behavior."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from agent.chatbot.data.models import QuestionPlan
from agent.chatbot.memory.models import Exchange
from agent.chatbot.memory.redis_store import ConversationConflict, ConversationLimit
from agent.chatbot.memory.service import ConversationService
from agent.chatbot.memory.summary import summarize
from agent.chatbot.memory.worker import archive_due
from tests.chatbot.fakes import memory_store

NOW = datetime(2026, 12, 3, tzinfo=UTC)


def exchange(request_id=None, fingerprint="same"):
    return Exchange(
        request_id=request_id or uuid4(),
        question="내 잔액",
        fingerprint=fingerprint,
        occurred_at=NOW,
        reply={
            "kind": "data",
            "paragraphs": ["100원"],
            "context": {"topic": "balance", "month": "2026-11"},
        },
    )


@pytest.mark.asyncio
async def test_close_freezes_transcript_and_late_answer_cannot_reopen_it():
    store = memory_store()
    service = ConversationService(store)
    owner, cid = uuid4(), uuid4()
    conversation, raw = await service.prepare(owner, cid, NOW)
    assert not store.connection.expiry
    await service.end(owner, cid, NOW)
    with pytest.raises(ConversationConflict):
        await service.append(conversation, raw, exchange(), NOW, None)
    frozen, _ = await store.load(owner, cid)
    assert frozen.state == "closing" and frozen.exchanges == []
    assert await service.current(owner, NOW) is None
    assert not store.connection.expiry


@pytest.mark.asyncio
async def test_concurrent_same_request_replays_once_and_different_content_conflicts():
    store = memory_store()
    service = ConversationService(store)
    owner, cid = uuid4(), uuid4()
    conversation, raw = await service.prepare(owner, cid, NOW)
    turn = exchange()
    results = await asyncio.gather(
        *[service.append(conversation, raw, turn, NOW, None) for _ in range(2)]
    )
    assert all(len(result.exchanges) == 1 for result in results)
    assert len((await store.load(owner, cid))[0].exchanges) == 1
    with pytest.raises(ConversationConflict):
        await service.append(conversation, raw, exchange(turn.request_id, "different"), NOW, None)


@pytest.mark.asyncio
async def test_only_one_active_conversation_per_owner_and_other_owners_are_isolated():
    store = memory_store()
    service = ConversationService(store)
    owner, other, cid = uuid4(), uuid4(), uuid4()
    await service.prepare(owner, cid, NOW)
    with pytest.raises(ConversationConflict):
        await service.prepare(owner, uuid4(), NOW)
    assert await store.load(other, cid) is None
    await service.prepare(other, cid, NOW)
    assert (await service.current(owner, NOW)).user_id == owner
    assert (await service.current(other, NOW)).user_id == other


@pytest.mark.asyncio
async def test_idle_conversation_is_queued_before_expiry_and_next_question_can_start_new():
    store = memory_store(idle_seconds=60)
    service = ConversationService(store)
    owner, cid = uuid4(), uuid4()
    conversation, raw = await service.prepare(owner, cid, NOW)
    await service.append(conversation, raw, exchange(), NOW, None)
    assert await service.current(owner, NOW + timedelta(seconds=59))
    assert await service.current(owner, NOW + timedelta(seconds=60)) is None
    assert (await store.load(owner, cid))[0].state == "closing"
    assert (owner, cid) in await store.due((NOW + timedelta(seconds=60)).timestamp())
    assert not store.connection.expiry
    await service.prepare(owner, uuid4(), NOW + timedelta(seconds=61))


@pytest.mark.asyncio
async def test_size_and_turn_limits_preserve_original_transcript():
    store = memory_store(max_turns=1, max_bytes=4096)
    service = ConversationService(store)
    owner, cid = uuid4(), uuid4()
    conversation, raw = await service.prepare(owner, cid, NOW)
    current = await service.append(conversation, raw, exchange(), NOW, None)
    _, raw = await store.load(owner, cid)
    with pytest.raises(ConversationLimit):
        await service.append(current, raw, exchange(), NOW, None)
    assert len((await store.load(owner, cid))[0].exchanges) == 1
    other, raw = await service.prepare(uuid4(), uuid4(), NOW)
    large = exchange().model_copy(update={"question": "가" * 5000})
    with pytest.raises(ConversationLimit):
        await service.append(other, raw, large, NOW, None)
    assert not (await store.load(other.user_id, other.id))[0].exchanges


class FakeDatabase:
    def __init__(self, fail=False):
        self.session_object = AsyncMock()
        if fail:
            self.session_object.commit.side_effect = OSError("synthetic PostgreSQL outage")

    @asynccontextmanager
    async def session(self):
        yield self.session_object


@pytest.mark.asyncio
async def test_archive_failure_retains_raw_and_success_replay_expires_only_after_commit(
    monkeypatch,
):
    store = memory_store(idle_seconds=60)
    service = ConversationService(store)
    owner, cid = uuid4(), uuid4()
    conversation, raw = await service.prepare(owner, cid, NOW)
    plan = QuestionPlan("expense", "2026-11", category="카페")
    await service.append(conversation, raw, exchange(), NOW, plan)
    archive = AsyncMock()
    monkeypatch.setattr("agent.chatbot.memory.worker.archive_summary", archive)
    failed_db = FakeDatabase(fail=True)
    assert await archive_due(store, failed_db, NOW + timedelta(minutes=2)) == 0
    closed, _ = await store.load(owner, cid)
    assert closed.state == "closing" and len(closed.exchanges) == 1
    assert not store.connection.expiry
    succeeded_db = FakeDatabase()
    assert await archive_due(store, succeeded_db, NOW + timedelta(minutes=3)) == 1
    succeeded_db.session_object.commit.assert_awaited_once()
    saved, _ = await store.load(owner, cid)
    assert saved.state == "archived" and len(saved.exchanges) == 1
    assert store.connection.expiry[store.key(owner, cid)] == 3600
    assert await archive_due(store, succeeded_db, NOW + timedelta(minutes=4)) == 0
    assert len(archive.await_args_list) == 2


@pytest.mark.asyncio
async def test_ack_failure_after_postgres_commit_safely_retries_archive(monkeypatch):
    store = memory_store(idle_seconds=60)
    service = ConversationService(store)
    owner, cid = uuid4(), uuid4()
    conversation, raw = await service.prepare(owner, cid, NOW)
    await service.append(conversation, raw, exchange(), NOW, None)
    await service.end(owner, cid, NOW)
    original = store.save
    failures = [True]

    async def interrupted_ack(conversation, expected, *, due_at):
        if conversation.state == "archived" and failures:
            failures.pop()
            raise OSError("ack interrupted")
        await original(conversation, expected, due_at=due_at)

    monkeypatch.setattr(store, "save", interrupted_ack)
    archive = AsyncMock()
    monkeypatch.setattr("agent.chatbot.memory.worker.archive_summary", archive)
    database = FakeDatabase()
    assert await archive_due(store, database, NOW) == 0
    assert not store.connection.expiry
    assert await archive_due(store, database, NOW + timedelta(seconds=61)) == 1
    assert archive.await_count == 2


@pytest.mark.asyncio
async def test_summary_keeps_structured_context_without_original_questions_or_answers():
    store = memory_store()
    service = ConversationService(store)
    conversation, raw = await service.prepare(uuid4(), uuid4(), NOW)
    turn = exchange().model_copy(update={"question": "절대로 SQL에 저장하지 않을 질문"})
    plan = QuestionPlan(
        "transactions", "2026-11", "카페", minimum="9007199254740993", direction="out"
    )
    conversation = await service.append(conversation, raw, turn, NOW, plan)
    summary = summarize(conversation)
    assert turn.question not in summary.summary and "100원" not in summary.summary
    assert summary.context["minimum"] == "9007199254740993"
    assert summary.context["category"] == "카페" and summary.turn_count == 1


@pytest.mark.asyncio
async def test_full_transcript_can_still_be_closed_and_archived_at_exact_byte_limit():
    store = memory_store()
    service = ConversationService(store)
    owner, cid = uuid4(), uuid4()
    conversation, raw = await service.prepare(owner, cid, NOW)
    turn = exchange().model_copy(update={"question": "가" * 2000})
    full = conversation.model_copy(deep=True)
    full.exchanges = [turn]
    store.settings.max_bytes = len(full.model_dump_json().encode())
    await service.append(conversation, raw, turn, NOW, None)
    await service.end(owner, cid, NOW)
    closed, raw = await store.load(owner, cid)
    assert closed.state == "closing" and closed.exchanges == [turn]
    await store.save(closed.model_copy(update={"state": "archived"}), raw, due_at=NOW.timestamp())
    assert store.connection.expiry[store.key(owner, cid)] == 3600
