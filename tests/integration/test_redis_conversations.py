"""Opt-in tests run the actual Lua script against isolated Redis keys; never FLUSHDB."""

import asyncio
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
import pytest_asyncio

from agent.chatbot.memory.config import ChatMemorySettings
from agent.chatbot.memory.models import Exchange
from agent.chatbot.memory.redis_store import ConversationConflict, RedisConversations
from agent.chatbot.memory.service import ConversationService

pytestmark = [
    pytest.mark.redis,
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.environ.get("RUN_REDIS_TESTS") != "1", reason="Requires explicit Redis test opt-in"
    ),
]


@pytest_asyncio.fixture
async def store():
    redis = pytest.importorskip("redis.asyncio")
    client = redis.Redis.from_url(
        os.environ.get("CHAT_TEST_REDIS_URL", "redis://127.0.0.1:6379/0"),
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=3,
    )
    prefix = f"flow:test:chat:{uuid4()}:"
    value = RedisConversations(client, ChatMemorySettings(_env_file=None))
    value.due_key = prefix + "due"
    value.key = lambda owner, cid: prefix + f"{owner}:session:{cid}"
    value.active_key = lambda owner: prefix + f"{owner}:active"
    try:
        yield value
    finally:
        keys = [key async for key in client.scan_iter(match=prefix + "*")]
        if keys:
            await client.delete(*keys)
        await client.aclose()


async def test_atomic_append_close_owner_isolation_and_archive_ttl(store):
    service = ConversationService(store)
    owner, other, cid = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    conversation, raw = await service.prepare(owner, cid, now)
    assert await store.connection.ttl(store.key(owner, cid)) == -1
    turn = Exchange(
        request_id=uuid4(), question="synthetic", reply={"kind": "data"}, occurred_at=now
    )
    results = await asyncio.gather(
        *[service.append(conversation, raw, turn, now, None) for _ in range(2)]
    )
    assert all(len(result.exchanges) == 1 for result in results)
    assert await store.load(other, cid) is None
    await service.end(owner, cid, now)
    with pytest.raises(ConversationConflict):
        await service.append(
            conversation, raw, turn.model_copy(update={"request_id": uuid4()}), now, None
        )
    closed, raw = await store.load(owner, cid)
    assert closed.state == "closing"
    assert await store.connection.ttl(store.key(owner, cid)) == -1
    assert (owner, cid) in await store.due(now.timestamp())
    await store.save(closed.model_copy(update={"state": "archived"}), raw, due_at=now.timestamp())
    assert 0 < await store.connection.ttl(store.key(owner, cid)) <= 3600
    assert not await store.due(now.timestamp())
    await service.prepare(owner, uuid4(), now)
