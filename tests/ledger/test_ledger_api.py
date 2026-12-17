"""Funding authorization, durable-result contracts and owner-scoped reads."""

from decimal import Decimal
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth.dependencies import get_current_user
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.api.main import create_app
from backend.database.models import FinancialProfile, User

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def context():
    user = User(id=uuid4(), role="CUSTOMER", status="ACTIVE")
    session = AsyncMock(spec=AsyncSession)
    app = create_app(Settings(environment="development"))
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_session] = lambda: session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, session, user, app


async def test_funding_uses_authenticated_actor_and_commits_replay(context, monkeypatch):
    client, session, user, _ = context
    clearing, account, key = uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(
        "backend.api.routes.ledger.ensure_clearing_account", AsyncMock(return_value=clearing)
    )
    movement = AsyncMock(return_value=(201, {"id": str(uuid4()), "amount": "50000"}, True))
    monkeypatch.setattr("backend.api.routes.ledger.post_movement", movement)
    response = await client.post(
        "/api/v1/development/funding",
        json={"account_id": str(account), "amount": "50000"},
        headers={"Idempotency-Key": str(key)},
    )
    assert response.status_code == 201
    assert response.headers["Idempotency-Replayed"] == "true"
    assert response.headers["Cache-Control"] == "no-store"
    assert movement.call_args.kwargs["actor_id"] == user.id
    assert movement.call_args.kwargs["destination_id"] == account
    assert movement.call_args.kwargs["source_id"] == clearing
    session.commit.assert_awaited_once()


@pytest.mark.parametrize("status", [404, 409])
async def test_rejections_are_committed_for_safe_retries(context, monkeypatch, status):
    client, session, _, _ = context
    monkeypatch.setattr(
        "backend.api.routes.ledger.ensure_clearing_account", AsyncMock(return_value=uuid4())
    )
    monkeypatch.setattr(
        "backend.api.routes.ledger.post_movement",
        AsyncMock(return_value=(status, {"detail": "Rejected"}, False)),
    )
    response = await client.post(
        "/api/v1/development/funding",
        json={"account_id": str(uuid4()), "amount": "1"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == status
    session.commit.assert_awaited_once()


async def test_database_failure_rolls_back_without_leaking_details(context, monkeypatch):
    client, session, _, _ = context
    monkeypatch.setattr(
        "backend.api.routes.ledger.ensure_clearing_account",
        AsyncMock(side_effect=OperationalError("secret", {}, Exception("private"))),
    )
    response = await client.post(
        "/api/v1/development/funding",
        json={"account_id": str(uuid4()), "amount": "1"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 503
    assert "secret" not in response.text and "private" not in response.text
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("environment", ["production", "test"])
async def test_funding_is_disabled_outside_development(context, environment):
    client, session, _, app = context
    app.state.settings = Settings(environment=environment)
    response = await client.post("/api/v1/development/funding", json={})
    assert response.status_code == 404
    assert (await client.get(f"/api/v1/development/funding-requests/{uuid4()}")).status_code == 404
    session.execute.assert_not_awaited()
    assert (await client.get("/api/v1/capabilities")).json() == {
        "development_funding": False,
        "development_demo_data": False,
    }


async def test_history_hides_other_accounts(context, monkeypatch):
    client, _, user, _ = context
    find = AsyncMock(return_value=None)
    monkeypatch.setattr("backend.api.routes.ledger.find_owned_account", find)
    account = uuid4()
    response = await client.get(f"/api/v1/accounts/{account}/transactions")
    assert response.status_code == 404
    assert find.call_args.args[1:] == (user.id, account)


async def test_summary_excludes_funding_and_internal_transfers_from_spending(context):
    client, session, user, _ = context
    session.execute.side_effect = [
        Mock(
            all=Mock(
                return_value=[
                    ("INCOME", "급여", Decimal(3400000), 1),
                    ("EXPENSE", "식비", Decimal(-200000), 20),
                    ("EXPENSE", "주거", Decimal(-650000), 1),
                    ("FUNDING", "개발용충전", Decimal(900000), 1),
                    ("TRANSFER", "저축", Decimal(0), 2),
                ]
            )
        ),
        Mock(all=Mock(return_value=[])),
    ]
    session.scalar.return_value = Decimal(2550000)
    session.get.return_value = FinancialProfile(
        user_id=user.id,
        display_name="김서연",
        occupation="디자이너",
        description="합성",
        synthetic=True,
    )
    response = await client.get("/api/v1/my-data?month=2026-11")
    assert response.status_code == 200
    body = response.json()
    assert body["income"] == "3400000"
    assert body["expense"] == "850000"
    assert body["net_income"] == "2550000"
    assert body["development_funding"] == "900000"
    assert body["expense_count"] == 21
    assert body["profile"]["synthetic"] is True
    assert body["categories"][0] == {"category": "주거", "amount": "650000"}
    assert response.headers["Cache-Control"] == "no-store"
    # Compile the actual joins too; mocking execution must not hide ambiguous SQL.
    for call in session.execute.call_args_list:
        str(call.args[0].compile())


async def test_anonymous_financial_endpoints_require_login():
    app = create_app(Settings(environment="development"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for path in [
            "/my-data",
            "/capabilities",
            f"/accounts/{uuid4()}/transactions",
            f"/development/funding-requests/{uuid4()}",
        ]:
            assert (await client.get(f"/api/v1{path}")).status_code == 401
        assert (await client.post("/api/v1/development/funding", json={})).status_code == 401
