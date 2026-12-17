"""Own-account transfer contracts and durable-result isolation."""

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
from backend.database.models import LedgerRequest, User
from backend.database.repositories.accounts import IdempotencyConflict

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def context():
    user = User(id=uuid4(), role="CUSTOMER", status="ACTIVE")
    session = AsyncMock(spec=AsyncSession)
    app = create_app(Settings(environment="production"))
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_session] = lambda: session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, session, user


def payload():
    return {
        "source_id": str(uuid4()),
        "destination_account_number": "100000000002",
        "amount": "12345",
    }


async def test_transfer_uses_authenticated_actor_and_is_available_in_production(
    context, monkeypatch
):
    client, session, user = context
    body = {"operation": "TRANSFER", "id": str(uuid4()), "amount": "12345"}
    movement = AsyncMock(return_value=(201, body, True))
    monkeypatch.setattr("backend.api.routes.transfers.post_movement", movement)
    request = payload()
    key = uuid4()
    response = await client.post(
        "/api/v1/transfers", json=request, headers={"Idempotency-Key": str(key)}
    )
    assert response.status_code == 201 and response.json() == body
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Idempotency-Replayed"] == "true"
    assert movement.call_args.kwargs["actor_id"] == user.id
    assert str(movement.call_args.kwargs["source_id"]) == request["source_id"]
    assert (
        movement.call_args.kwargs["destination_account_number"]
        == request["destination_account_number"]
    )
    assert movement.call_args.kwargs["request_key"] == key
    assert movement.call_args.kwargs["kind"] == "TRANSFER"
    session.commit.assert_awaited_once()


@pytest.mark.parametrize("status", [404, 409, 422])
async def test_rejections_are_committed_and_recoverable(context, monkeypatch, status):
    client, session, _ = context
    monkeypatch.setattr(
        "backend.api.routes.transfers.post_movement",
        AsyncMock(return_value=(status, {"operation": "TRANSFER", "code": "REJECTED"}, False)),
    )
    response = await client.post(
        "/api/v1/transfers", json=payload(), headers={"Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == status
    session.commit.assert_awaited_once()


@pytest.mark.parametrize(
    "change",
    [
        {"amount": "0"},
        {"amount": "-1"},
        {"amount": "1.1"},
        {"amount": "01"},
        {"amount": 100},
        {"amount": "NaN"},
        {"amount": "1" * 21},
        {"destination_account_number": "not-a-number"},
        {"destination_account_number": 100000000002},
        {"actor_id": str(uuid4())},
        {"balance": "100"},
    ],
)
async def test_invalid_money_account_numbers_and_controlled_fields_are_rejected(
    context, monkeypatch, change
):
    client, session, _ = context
    movement = AsyncMock()
    monkeypatch.setattr("backend.api.routes.transfers.post_movement", movement)
    response = await client.post(
        "/api/v1/transfers", json={**payload(), **change}, headers={"Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == 422
    movement.assert_not_awaited()
    session.commit.assert_not_awaited()


async def test_missing_request_key_is_rejected(context):
    client, _, _ = context
    assert (await client.post("/api/v1/transfers", json=payload())).status_code == 422


@pytest.mark.parametrize(
    "exception,status",
    [
        (IdempotencyConflict(), 409),
        (OperationalError("private", {}, Exception("secret")), 503),
    ],
)
async def test_errors_roll_back_without_leaking_database_details(
    context, monkeypatch, exception, status
):
    client, session, _ = context
    monkeypatch.setattr(
        "backend.api.routes.transfers.post_movement", AsyncMock(side_effect=exception)
    )
    response = await client.post(
        "/api/v1/transfers", json=payload(), headers={"Idempotency-Key": str(uuid4())}
    )
    assert response.status_code == status
    assert "private" not in response.text and "secret" not in response.text
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()


async def test_result_lookup_is_scoped_to_actor_key_and_transfer_operation(context):
    client, session, user = context
    key = uuid4()
    session.scalar.return_value = LedgerRequest(
        response_status=409, response_body={"operation": "TRANSFER", "code": "INSUFFICIENT_BALANCE"}
    )
    response = await client.get(f"/api/v1/transfers/requests/{key}")
    assert response.status_code == 200
    assert response.json()["status"] == 409
    assert response.headers["Cache-Control"] == "no-store"
    values = session.scalar.call_args.args[0].compile().params.values()
    assert user.id in values and key in values and "TRANSFER" in values
    session.scalar.return_value = None
    assert (await client.get(f"/api/v1/transfers/requests/{uuid4()}")).status_code == 404


async def test_anonymous_transfers_and_results_are_rejected():
    app = create_app(Settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.post("/api/v1/transfers", json=payload())).status_code == 401
        assert (await client.get(f"/api/v1/transfers/requests/{uuid4()}")).status_code == 401
