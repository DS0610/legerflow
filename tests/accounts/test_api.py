"""Account API validation and ownership boundaries without real financial data."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth.dependencies import get_current_user
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.api.main import create_app
from backend.api.routes.accounts import decode_cursor, encode_cursor
from backend.database.models import Account, User
from backend.database.repositories.accounts import IdempotencyConflict

pytestmark = pytest.mark.asyncio


@pytest.fixture
def user() -> User:
    return User(id=uuid4(), email="accounts@example.invalid", status="ACTIVE", role="CUSTOMER")


@pytest.fixture
def session() -> AsyncMock:
    return AsyncMock(spec=AsyncSession)


@pytest_asyncio.fixture
async def client(user: User, session: AsyncMock) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_current_user] = lambda: user

    async def provide_session():
        yield session

    app.dependency_overrides[get_session] = provide_session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


def account(owner_id: UUID, balance: str = "0") -> Account:
    return Account(
        id=uuid4(),
        account_number="100000000001",
        owner_id=owner_id,
        kind="CUSTOMER",
        currency="KRW",
        status="ACTIVE",
        balance=Decimal(balance),
        created_at=datetime.now(UTC),
    )


async def test_open_uses_authenticated_owner_and_preserves_replay(
    client, user, session, monkeypatch
):
    from backend.api.routes.accounts import AccountResponse

    body = AccountResponse.model_validate(account(user.id)).model_dump(mode="json")
    key = uuid4()
    opening = AsyncMock(side_effect=[(body, False), (body, True)])
    monkeypatch.setattr("backend.api.routes.accounts.open_account", opening)
    first = await client.post("/api/v1/accounts", headers={"Idempotency-Key": str(key)}, json={})
    replay = await client.post(
        "/api/v1/accounts", headers={"Idempotency-Key": str(key)}, json={"currency": "KRW"}
    )
    assert first.status_code == replay.status_code == 201
    assert first.json() == replay.json() == body
    assert first.headers["Cache-Control"] == "no-store"
    assert replay.headers["Idempotency-Replayed"] == "true"
    assert first.json()["balance"] == "0"
    assert first.json()["account_number"] == "100000000001"
    assert opening.call_args_list[0].args[:3] == (session, user.id, key)
    assert opening.call_args_list[0].args == opening.call_args_list[1].args
    assert session.commit.await_count == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"balance": "500"},
        {"owner_id": str(uuid4())},
        {"kind": "SYSTEM"},
        {"currency": "USD"},
        {"account_number": "100000000001"},
    ],
)
async def test_open_rejects_controlled_fields(client, payload):
    result = await client.post(
        "/api/v1/accounts", headers={"Idempotency-Key": str(uuid4())}, json=payload
    )
    assert result.status_code == 422


async def test_open_requires_valid_request_key(client):
    assert (await client.post("/api/v1/accounts", json={})).status_code == 422
    assert (
        await client.post("/api/v1/accounts", headers={"Idempotency-Key": "bad"}, json={})
    ).status_code == 422


async def test_list_cursor_and_money_precision(client, user, session, monkeypatch):
    rows = [account(user.id, "99999999999999999999"), account(user.id)]
    listing = AsyncMock(return_value=rows)
    monkeypatch.setattr("backend.api.routes.accounts.list_owned_accounts", listing)
    response = await client.get("/api/v1/accounts?limit=1")
    assert response.status_code == 200
    assert response.json()["items"][0]["balance"] == "99999999999999999999"
    assert response.json()["items"][0]["account_number"] == rows[0].account_number
    cursor = response.json()["next_cursor"]
    assert decode_cursor(cursor) == (rows[0].created_at, rows[0].id)
    await client.get("/api/v1/accounts", params={"limit": 1, "cursor": cursor})
    listing.assert_awaited_with(session, user.id, 2, (rows[0].created_at, rows[0].id))
    assert "owner_id" not in response.json()["items"][0]


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=101", "cursor=bad!", "cursor=e30", "cursor=" + "a" * 513]
)
async def test_list_rejects_invalid_pagination(client, query):
    assert (await client.get(f"/api/v1/accounts?{query}")).status_code == 422


async def test_detail_always_passes_owner_and_hides_unknown_account(
    client, user, session, monkeypatch
):
    row = account(user.id)
    lookup = AsyncMock(side_effect=[row, None, None])
    monkeypatch.setattr("backend.api.routes.accounts.find_owned_account", lookup)
    response = await client.get(f"/api/v1/accounts/{row.id}")
    assert response.status_code == 200
    assert response.json()["account_number"] == row.account_number
    lookup.assert_awaited_with(session, user.id, row.id)
    missing = await client.get(f"/api/v1/accounts/{uuid4()}")
    foreign = await client.get(f"/api/v1/accounts/{uuid4()}")
    assert missing.status_code == foreign.status_code == 404
    assert missing.json() == foreign.json()


@pytest.mark.parametrize(
    "error,code",
    [(IdempotencyConflict(), 409), (OperationalError("private", {}, Exception("secret")), 503)],
)
async def test_failed_open_rolls_back_and_hides_internal_errors(
    client, session, monkeypatch, error, code
):
    monkeypatch.setattr("backend.api.routes.accounts.open_account", AsyncMock(side_effect=error))
    response = await client.post(
        "/api/v1/accounts", headers={"Idempotency-Key": str(uuid4())}, json={}
    )
    assert response.status_code == code
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()
    assert "private" not in response.text and "secret" not in response.text


async def test_anonymous_account_access_is_rejected():
    app = create_app(Settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for method, path in [
            ("GET", "/api/v1/accounts"),
            ("GET", f"/api/v1/accounts/{uuid4()}"),
            ("POST", "/api/v1/accounts"),
            ("PATCH", f"/api/v1/accounts/{uuid4()}"),
        ]:
            assert (
                await client.request(method, path, json={} if method in ("POST", "PATCH") else None)
            ).status_code == 401


async def test_timezone_less_cursor_is_rejected():
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        decode_cursor(encode_cursor(datetime(2026, 1, 1), uuid4()))


async def test_rename_trims_name_and_uses_authenticated_owner(client, user, session, monkeypatch):
    row = account(user.id, "99999999999999999999")
    row.display_name = "여행 통장"
    rename = AsyncMock(return_value=row)
    monkeypatch.setattr("backend.api.routes.accounts.rename_owned_account", rename)
    response = await client.patch(
        f"/api/v1/accounts/{row.id}", json={"display_name": "  여행 통장  "}
    )
    assert response.status_code == 200
    assert response.json()["display_name"] == "여행 통장"
    assert response.json()["account_number"] == row.account_number
    assert response.json()["balance"] == "99999999999999999999"
    assert response.headers["Cache-Control"] == "no-store"
    rename.assert_awaited_once_with(session, user.id, row.id, "여행 통장")
    session.commit.assert_awaited_once()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": "가" * 61},
        {"display_name": None},
        {"display_name": 123},
        {"display_name": "생활\n통장"},
        {"display_name": "생활\x00통장"},
        {"display_name": "생활 통장", "balance": "100"},
        {"display_name": "생활 통장", "owner_id": str(uuid4())},
    ],
)
async def test_rename_rejects_invalid_names_and_protected_fields(
    client, session, monkeypatch, payload
):
    rename = AsyncMock()
    monkeypatch.setattr("backend.api.routes.accounts.rename_owned_account", rename)
    response = await client.patch(f"/api/v1/accounts/{uuid4()}", json=payload)
    assert response.status_code == 422
    rename.assert_not_awaited()
    session.commit.assert_not_awaited()


async def test_rename_hides_foreign_or_missing_accounts(client, session, monkeypatch):
    monkeypatch.setattr(
        "backend.api.routes.accounts.rename_owned_account", AsyncMock(return_value=None)
    )
    first = await client.patch(f"/api/v1/accounts/{uuid4()}", json={"display_name": "비상금"})
    second = await client.patch(f"/api/v1/accounts/{uuid4()}", json={"display_name": "비상금"})
    assert first.status_code == second.status_code == 404
    assert first.json() == second.json()
    session.commit.assert_not_awaited()


async def test_failed_rename_rolls_back(client, session, monkeypatch):
    monkeypatch.setattr(
        "backend.api.routes.accounts.rename_owned_account",
        AsyncMock(
            side_effect=OperationalError("private", {}, Exception("secret")),
        ),
    )
    result = await client.patch(f"/api/v1/accounts/{uuid4()}", json={"display_name": "비상금"})
    assert result.status_code == 503
    assert "private" not in result.text and "secret" not in result.text
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()
