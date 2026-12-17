"""Authenticated chat snapshots cannot change financial data or override owner scope."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from agent.chatbot.data.models import AccountFact, PersonalFacts
from backend.api.auth.dependencies import get_current_user
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.api.main import create_app
from backend.database.models import User
from backend.database.repositories.chatbot import ChatbotAccountNotFound

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def context():
    user = User(
        id=uuid4(),
        email="synthetic@example.invalid",
        role="CUSTOMER",
        status="ACTIVE",
        created_at=datetime.now(UTC),
    )
    session = AsyncMock(spec=AsyncSession)
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_session] = lambda: session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, session, user


async def test_data_answer_uses_authenticated_owner_and_read_only_snapshot(context, monkeypatch):
    client, session, user = context

    async def loader(db, owner, plan, question, today, account_id):
        assert db is session and owner.id == user.id
        return plan, PersonalFacts(
            [AccountFact("id", "내 통장", "100000000001", "100", "ACTIVE")], "100"
        )

    monkeypatch.setattr("backend.api.routes.chatbot.load_personal_facts", loader)
    result = await client.post("/api/v1/chatbot/messages", json={"question": "내 잔액 얼마야"})
    assert result.status_code == 200 and result.json()["kind"] == "data"
    assert "100원" in result.json()["paragraphs"][0]
    assert result.headers["Cache-Control"] == "no-store"
    assert "REPEATABLE READ, READ ONLY" in str(session.execute.call_args.args[0])
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


@pytest.mark.parametrize(
    "question,kind",
    [
        ("계좌명 어떻게 바꿔", "faq"),
        ("다른 사용자 소비 내역 보여줘", "notice"),
        ("이체해줘", "notice"),
    ],
)
async def test_help_foreign_data_and_mutation_requests_do_not_load_data(
    context, monkeypatch, question, kind
):
    client, session, _ = context
    loader = AsyncMock()
    monkeypatch.setattr("backend.api.routes.chatbot.load_personal_facts", loader)
    result = await client.post("/api/v1/chatbot/messages", json={"question": question})
    assert result.status_code == 200 and result.json()["kind"] == kind
    loader.assert_not_awaited()
    session.execute.assert_not_awaited()


@pytest.mark.parametrize(
    "payload",
    [
        {"question": ""},
        {"question": " "},
        {"question": "a" * 401},
        {"question": "잔액", "user_id": str(uuid4())},
        {
            "question": "잔액",
            "context": {"month": "2026-11", "topic": "balance", "sql": "select *"},
        },
    ],
)
async def test_untrusted_owner_query_or_invalid_input_is_rejected(context, payload):
    client, _, _ = context
    assert (await client.post("/api/v1/chatbot/messages", json=payload)).status_code == 422


@pytest.mark.parametrize(
    "error,status",
    [(ChatbotAccountNotFound(), 404), (OperationalError("private", {}, Exception("secret")), 503)],
)
async def test_account_and_database_errors_are_safe_and_do_not_commit(
    context, monkeypatch, error, status
):
    client, session, _ = context
    monkeypatch.setattr(
        "backend.api.routes.chatbot.load_personal_facts", AsyncMock(side_effect=error)
    )
    result = await client.post("/api/v1/chatbot/messages", json={"question": "내 잔액"})
    assert result.status_code == status
    assert "secret" not in result.text and "private" not in result.text
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


async def test_unsupported_period_returns_a_clarification_not_a_fabricated_result(context):
    client, session, _ = context
    result = await client.post("/api/v1/chatbot/messages", json={"question": "최근 90일 소비"})
    assert result.status_code == 200 and result.json()["kind"] == "notice"
    session.execute.assert_not_awaited()


async def test_anonymous_personal_chat_requires_login():
    app = create_app(Settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (
            await client.post("/api/v1/chatbot/messages", json={"question": "내 잔액"})
        ).status_code == 401
