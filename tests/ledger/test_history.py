"""History validation, owner boundaries, literal search and multi-account pagination."""

from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth.dependencies import get_current_user
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.api.history_filters import HistoryQuery, decode_history_cursor, encode_history_cursor
from backend.api.main import create_app
from backend.database.models import Account, JournalEntry, Posting, User
from backend.database.repositories.history import HistoryFilter, history_statement


@pytest_asyncio.fixture
async def context():
    user = User(id=uuid4(), role="CUSTOMER", status="ACTIVE")
    session = AsyncMock(spec=AsyncSession)
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_session] = lambda: session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, session, user


def test_filters_use_korean_date_boundaries_and_exact_amounts():
    filters = HistoryQuery(
        date_from=date(2026, 11, 1),
        date_to=date(2026, 11, 30),
        min_amount="9007199254740993",
        q="  가상 카페  ",
    ).filters()
    assert filters.start.isoformat() == "2026-10-31T15:00:00+00:00"
    assert filters.end.isoformat() == "2026-11-30T15:00:00+00:00"
    assert filters.minimum == Decimal("9007199254740993") and filters.merchant == "가상 카페"


def test_repository_always_scopes_owner_and_escapes_search_wildcards():
    owner, account = uuid4(), uuid4()
    statement = history_statement(
        owner,
        HistoryFilter(
            direction="out", minimum=Decimal(10), maximum=Decimal(20), merchant="50%_\\shop"
        ),
        account,
    )
    compiled = statement.compile(dialect=postgresql.dialect())
    assert owner in compiled.params.values() and account in compiled.params.values()
    assert "%50\\%\\_\\\\shop%" in compiled.params.values()
    assert "accounts.owner_id =" in str(compiled)
    assert "abs(postings.signed_amount)" in str(compiled)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "date_from=2026-12-02&date_to=2026-11-01",
        "date_from=bad",
        "min_amount=-1",
        "max_amount=1.5",
        "min_amount=01",
        "min_amount=20&max_amount=10",
        "direction=expense",
        "limit=101",
        "q=" + "a" * 101,
        "cursor=bad!",
        "owner_id=other",
    ],
)
async def test_invalid_queries_do_not_hit_history_repository(context, monkeypatch, query):
    client, _, _ = context
    listing = AsyncMock()
    monkeypatch.setattr("backend.api.routes.ledger.list_history", listing)
    response = await client.get(f"/api/v1/transactions?{query}")
    assert response.status_code == 422
    listing.assert_not_awaited()


@pytest.mark.asyncio
async def test_cross_account_cursor_keeps_both_sides_of_the_same_transfer(context, monkeypatch):
    client, _, user = context
    timestamp, journal_id = datetime.now(UTC), uuid4()
    accounts = [
        Account(
            id=uuid4(),
            account_number=f"10000000000{index}",
            owner_id=user.id,
            display_name="가상 통장",
        )
        for index in (1, 2)
    ]
    journal = JournalEntry(
        id=journal_id,
        kind="TRANSFER",
        merchant="내 통장끼리 이체",
        category="통장 이동",
        occurred_at=timestamp,
    )
    rows = [
        (journal, Posting(signed_amount=Decimal(amount), balance_after=Decimal(0)), account)
        for amount, account in zip(("10", "-10"), accounts, strict=True)
    ]
    listing = AsyncMock(side_effect=[rows, rows[1:]])
    monkeypatch.setattr("backend.api.routes.ledger.list_history", listing)
    first = await client.get("/api/v1/transactions?limit=1&q=통장")
    cursor = first.json()["next_cursor"]
    assert decode_history_cursor(cursor) == (timestamp, journal_id, accounts[0].id)
    assert first.headers["Cache-Control"] == "no-store"
    assert first.json()["items"][0]["account_id"] == str(accounts[0].id)
    second = await client.get(
        "/api/v1/transactions",
        params={"limit": 1, "cursor": cursor, "q": "통장"},
    )
    assert second.status_code == 200 and second.json()["next_cursor"] is None
    assert listing.call_args.args[1] == user.id
    assert (
        listing.call_args.args[2].direction == "all"
        and listing.call_args.args[2].merchant == "통장"
    )
    assert listing.call_args.args[-1] == (timestamp, journal_id, accounts[0].id)


def test_cursor_rejects_naive_time_or_wrong_account():
    from fastapi import HTTPException

    account = uuid4()
    with pytest.raises(HTTPException):
        decode_history_cursor(encode_history_cursor(datetime(2026, 11, 1), uuid4(), account))
    with pytest.raises(HTTPException):
        decode_history_cursor(encode_history_cursor(datetime.now(UTC), uuid4(), account), uuid4())


@pytest.mark.asyncio
async def test_analysis_api_passes_only_scoped_groups_to_the_agent(context, monkeypatch):
    from agent.spending import ExpenseGroup

    client, session, user = context
    groups = AsyncMock(
        return_value=[
            ExpenseGroup(date(2020, 11, 1), "식비", "가상 카페", Decimal(100), 1, Decimal(100))
        ]
    )
    monkeypatch.setattr("backend.api.routes.ledger.expense_groups", groups)
    result = await client.get("/api/v1/my-data/analysis?month=2020-11")
    assert result.status_code == 200 and result.json()["total"] == "100"
    assert result.headers["Cache-Control"] == "no-store"
    assert groups.call_args.args[1] == user.id
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_read_endpoints_require_authentication():
    app = create_app(Settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/api/v1/transactions")).status_code == 401
        assert (await client.get("/api/v1/my-data/analysis")).status_code == 401
