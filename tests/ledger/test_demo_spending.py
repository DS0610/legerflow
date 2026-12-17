"""Synthetic-data mutations are authenticated, development-only and use the current user."""

from unittest.mock import AsyncMock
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
from backend.database.models import User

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


@pytest.mark.parametrize("created,status", [(300, 201), (0, 200)])
async def test_seed_targets_authenticated_user_and_commits_once(
    context, monkeypatch, created, status
):
    client, session, user, _ = context
    body = {
        "created": created,
        "replayed": 300 - created,
        "accounts": 3,
        "expense_count": 280,
        "months": ["2026-11"],
    }
    seed = AsyncMock(return_value=body)
    monkeypatch.setattr("backend.api.routes.ledger.seed_spending_for_user", seed)
    response = await client.post("/api/v1/development/demo-data", json={})
    assert response.status_code == status and response.json() == body
    assert response.headers["Cache-Control"] == "no-store"
    assert seed.call_args.args[0] is session and seed.call_args.args[1] == user.id
    session.commit.assert_awaited_once()


@pytest.mark.parametrize("environment", ["test", "production"])
async def test_seed_endpoint_is_hidden_outside_development(context, monkeypatch, environment):
    client, session, _, app = context
    app.state.settings = Settings(environment=environment)
    seed = AsyncMock()
    monkeypatch.setattr("backend.api.routes.ledger.seed_spending_for_user", seed)
    assert (await client.post("/api/v1/development/demo-data", json={})).status_code == 404
    seed.assert_not_awaited()
    session.commit.assert_not_awaited()


async def test_seed_rejects_owner_override(context, monkeypatch):
    client, _, _, _ = context
    seed = AsyncMock()
    monkeypatch.setattr("backend.api.routes.ledger.seed_spending_for_user", seed)
    assert (
        await client.post("/api/v1/development/demo-data", json={"user_id": str(uuid4())})
    ).status_code == 422
    seed.assert_not_awaited()


@pytest.mark.parametrize(
    "error,status",
    [(ValueError("private"), 409), (OperationalError("secret", {}, Exception("private")), 503)],
)
async def test_failed_seed_rolls_back_and_hides_internal_details(
    context, monkeypatch, error, status
):
    client, session, _, _ = context
    monkeypatch.setattr(
        "backend.api.routes.ledger.seed_spending_for_user", AsyncMock(side_effect=error)
    )
    response = await client.post("/api/v1/development/demo-data", json={})
    assert response.status_code == status
    assert "private" not in response.text and "secret" not in response.text
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()


async def test_seed_requires_login():
    app = create_app(Settings(environment="development"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.post("/api/v1/development/demo-data", json={})).status_code == 401


async def test_current_empty_month_mode_and_timestamp_are_forwarded_to_atomic_seed(
    context, monkeypatch
):
    client, session, user, _ = context
    seed = AsyncMock(return_value={"created": 0})
    monkeypatch.setattr("backend.api.routes.ledger.seed_spending_for_user", seed)
    response = await client.post(
        "/api/v1/development/demo-data", json={"current_month_if_empty": True}
    )
    assert response.status_code == 200
    assert seed.await_args.args[1] == user.id
    assert seed.await_args.kwargs["current_month_if_empty"] is True
    assert seed.await_args.kwargs["as_of"].date() == seed.await_args.args[2]
    session.commit.assert_awaited_once()
