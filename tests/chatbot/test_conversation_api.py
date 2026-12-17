"""Authenticated persistence, owner isolation, request replay and authoritative context."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth.dependencies import get_current_user
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.api.main import create_app
from backend.api.routes.chat_conversations import get_conversations
from backend.database.models import ChatSummary, User
from tests.chatbot.fakes import memory_store

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def setup(monkeypatch):
    owner = User(id=uuid4(), email="synthetic@example.invalid", role="CUSTOMER", status="ACTIVE")
    session = AsyncMock(spec=AsyncSession)
    store = memory_store()
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_current_user] = lambda: owner
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_conversations] = lambda: store
    summary_loader = AsyncMock(return_value=None)
    monkeypatch.setattr("backend.api.routes.chat_conversations.find_summary", summary_loader)
    seen = []

    async def answer(payload, user, db, response, **kwargs):
        assert user.id == owner.id
        seen.append(payload)
        return {
            "kind": "data",
            "paragraphs": ["실제 조회 결과"],
            "source": "본인 데이터",
            "as_of": datetime.now(UTC).isoformat(),
            "link": {"to": "/my-data", "label": "보기"},
            "context": {"topic": "expense", "month": "2026-11", "category": "카페"},
        }

    monkeypatch.setattr("backend.api.routes.chat_conversations.answer_message", answer)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, store, owner, session, seen, summary_loader


def message(**kwargs):
    return {
        "conversation_id": str(uuid4()),
        "request_id": str(uuid4()),
        "question": "지난달 소비",
        **kwargs,
    }


async def test_saved_request_replay_does_not_duplicate_or_requery_and_context_is_server_owned(
    setup,
):
    client, store, owner, session, seen, _ = setup
    payload = message()
    first = await client.post("/api/v1/chatbot/conversations/messages", json=payload)
    assert first.status_code == 200 and first.headers["cache-control"] == "no-store"
    repeat = await client.post("/api/v1/chatbot/conversations/messages", json=payload)
    assert repeat.json() == first.json() and len(seen) == 1
    current = (await client.get("/api/v1/chatbot/conversations/current")).json()["conversation"]
    assert len(current["exchanges"]) == 1
    second = message(conversation_id=payload["conversation_id"], question="그럼 이번 달은?")
    assert (
        await client.post("/api/v1/chatbot/conversations/messages", json=second)
    ).status_code == 200
    assert seen[1].context.category == "카페"
    assert (await store.current(owner.id))[0].context.category == "카페"
    session.commit.assert_not_awaited()


async def test_same_request_id_with_different_question_is_rejected(setup):
    client, _, _, _, seen, _ = setup
    payload = message()
    assert (
        await client.post("/api/v1/chatbot/conversations/messages", json=payload)
    ).status_code == 200
    payload["question"] = "다른 질문"
    assert (
        await client.post("/api/v1/chatbot/conversations/messages", json=payload)
    ).status_code == 409
    assert len(seen) == 1


async def test_end_keeps_raw_until_worker_archives_and_rejects_late_questions(setup):
    client, store, owner, _, _, _ = setup
    payload = message()
    await client.post("/api/v1/chatbot/conversations/messages", json=payload)
    assert (
        await client.post(
            "/api/v1/chatbot/conversations/end",
            json={"conversation_id": payload["conversation_id"]},
        )
    ).status_code == 200
    assert (await client.get("/api/v1/chatbot/conversations/current")).json()[
        "conversation"
    ] is None
    from uuid import UUID

    closed, _ = await store.load(owner.id, UUID(payload["conversation_id"]))
    assert closed.exchanges and closed.state == "closing"
    assert not store.connection.expiry
    payload["request_id"] = str(uuid4())
    assert (
        await client.post("/api/v1/chatbot/conversations/messages", json=payload)
    ).status_code == 409


async def test_foreign_summary_cannot_be_resumed_or_foreign_conversation_closed(setup):
    client, _, _, _, seen, loader = setup
    missing_id = str(uuid4())
    assert (
        await client.post("/api/v1/chatbot/conversations/end", json={"conversation_id": missing_id})
    ).status_code == 404
    result = await client.post(
        "/api/v1/chatbot/conversations/messages", json=message(resume_id=missing_id)
    )
    assert result.status_code == 404 and not seen


async def test_resume_uses_saved_context_and_refreshes_financial_answer(setup):
    client, _, owner, _, seen, loader = setup
    summary_id = uuid4()
    summary = ChatSummary(
        user_id=owner.id,
        conversation_id=summary_id,
        context={"topic": "expense", "month": "2026-10", "category": "식비"},
    )
    loader.side_effect = [None, summary]
    result = await client.post(
        "/api/v1/chatbot/conversations/messages",
        json=message(resume_id=str(summary_id), question="그럼 지난달은?"),
    )
    assert result.status_code == 200 and len(seen) == 1
    assert seen[0].context.month == "2026-10" and seen[0].context.category == "식비"
    assert result.json()["paragraphs"] == ["실제 조회 결과"]
    assert all(call.args[1] == owner.id for call in loader.await_args_list)


async def test_storage_failure_is_explicit_and_does_not_return_unsaved_answer(setup):
    client, store, _, _, seen, _ = setup
    store.connection.fail = True
    result = await client.post("/api/v1/chatbot/conversations/messages", json=message())
    assert result.status_code == 503 and not seen
    assert "synthetic" not in result.text


@pytest.mark.parametrize(
    "extra", [{"user_id": str(uuid4())}, {"context": {"topic": "balance"}}, {"sql": "SELECT"}]
)
async def test_owner_context_or_sql_cannot_be_supplied_by_client(setup, extra):
    client, _, _, _, _, _ = setup
    assert (
        await client.post("/api/v1/chatbot/conversations/messages", json=message(**extra))
    ).status_code == 422


async def test_summaries_pagination_and_owner_scope(setup, monkeypatch):
    client, _, owner, session, _, _ = setup
    loader = AsyncMock(return_value=[])
    monkeypatch.setattr("backend.api.routes.chat_conversations.list_summaries", loader)
    result = await client.get("/api/v1/chatbot/conversations/summaries")
    assert result.status_code == 200 and result.json() == {"items": [], "next_cursor": None}
    assert loader.await_args.args[1] == owner.id
    assert (
        await client.get("/api/v1/chatbot/conversations/summaries?before=2026-11-01T00:00:00")
    ).status_code == 422
    assert (
        await client.get("/api/v1/chatbot/conversations/summaries?limit=100")
    ).status_code == 422
    session.commit.assert_not_awaited()


async def test_anonymous_cannot_read_or_write_conversations():
    app = create_app(Settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for path in ["current", "summaries"]:
            assert (await client.get(f"/api/v1/chatbot/conversations/{path}")).status_code == 401
        assert (
            await client.post("/api/v1/chatbot/conversations/messages", json=message())
        ).status_code == 401


async def test_history_list_contains_only_title_dates_and_detail_contains_saved_dialogue(
    setup, monkeypatch
):
    client, _, owner, _, _, find = setup
    now = datetime.now(UTC)
    record = ChatSummary(
        user_id=owner.id,
        conversation_id=uuid4(),
        title="카페 소비 확인",
        summary="지난달 카페 소비를 확인했습니다.",
        topics=["소비"],
        periods=["2026-11"],
        context={"topic": "expense", "month": "2026-11"},
        turn_count=1,
        created_at=now,
        ended_at=now,
        saved_at=now,
        summary_model="qwen3:4b",
        exchanges=[
            {
                "request_id": str(uuid4()),
                "question": "지난달 카페 소비",
                "reply": {"paragraphs": ["당시 조회 결과"]},
                "occurred_at": now.isoformat(),
            }
        ],
    )
    listing = AsyncMock(return_value=[record])
    monkeypatch.setattr("backend.api.routes.chat_conversations.list_summaries", listing)
    result = await client.get("/api/v1/chatbot/conversations/summaries")
    assert result.status_code == 200
    item = result.json()["items"][0]
    assert set(item) == {"id", "title", "ended_at", "saved_at"}
    assert item["saved_at"] == now.isoformat()
    assert listing.await_args.kwargs["limit"] == 10
    find.return_value = record
    detail = await client.get(f"/api/v1/chatbot/conversations/summaries/{record.conversation_id}")
    assert detail.status_code == 200 and detail.json()["exchanges"] == record.exchanges
    assert detail.json()["summary"] == record.summary
    assert find.await_args.args[1] == owner.id
    find.return_value = None
    assert (
        await client.get(f"/api/v1/chatbot/conversations/summaries/{uuid4()}")
    ).status_code == 404


async def test_end_signals_archival_worker_immediately(setup):
    import asyncio

    client, _, _, _, _, _ = setup
    wake = asyncio.Event()
    client._transport.app.state.chat_archive_wake = wake
    payload = message()
    assert (
        await client.post("/api/v1/chatbot/conversations/messages", json=payload)
    ).status_code == 200
    result = await client.post(
        "/api/v1/chatbot/conversations/end",
        json={
            "conversation_id": payload["conversation_id"],
        },
    )
    assert result.status_code == 200 and wake.is_set()
