"""Current-month defaults and repeatable synthetic transactions up to the observed time."""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.routes.ledger import month_bounds
from backend.database.models import Account, User
from backend.database.seed_persona import demo_events
from backend.database.seed_spending import seed_spending_for_user

SEOUL = ZoneInfo("Asia/Seoul")


def test_default_month_uses_current_seoul_month_and_explicit_selection_is_preserved(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 31, 15, 1, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr("backend.api.routes.ledger.datetime", Clock)
    assert month_bounds(None)[0] == "2027-01"
    assert month_bounds("2026-11")[0] == "2026-11"


@pytest.mark.parametrize("today", [date(2026, 12, 4), date(2027, 1, 1), date(2024, 2, 29)])
def test_current_month_events_are_stable_have_no_future_timestamps_and_extend_without_rewriting(
    today,
):
    now = datetime(today.year, today.month, today.day, 13, tzinfo=SEOUL)
    events = demo_events(today, months=6, include_current=True, as_of=now)
    assert any(
        item.occurred_at.astimezone(SEOUL).strftime("%Y-%m") == today.strftime("%Y-%m")
        for item in events
    )
    assert all(item.occurred_at <= now for item in events)
    assert len({item.key for item in events}) == len(events)
    later = demo_events(today, months=6, include_current=True, as_of=now.replace(hour=23))
    by_key = {item.key: item for item in later}
    assert all(by_key[item.key] == item for item in events)


@pytest.mark.asyncio
async def test_current_only_seed_writes_owner_scoped_data_then_skips_when_month_has_expenses(
    monkeypatch,
):
    owner, clearing = uuid4(), uuid4()
    session = AsyncMock(spec=AsyncSession)
    posted = []
    expense_count = 0

    async def get(model, key):
        if model is User:
            return User(id=owner, role="CUSTOMER", status="ACTIVE")
        return Account(id=key, owner_id=owner, kind="CUSTOMER", status="ACTIVE", currency="KRW")

    async def scalar(statement):
        return expense_count

    async def post(db, **kwargs):
        nonlocal expense_count
        posted.append(kwargs)
        expense_count += kwargs["kind"] == "EXPENSE"
        return 201, {}, False

    session.get.side_effect = get
    session.scalar.side_effect = scalar
    monkeypatch.setattr(
        "backend.database.seed_spending.ensure_clearing_account", AsyncMock(return_value=clearing)
    )
    monkeypatch.setattr("backend.database.seed_spending.post_movement", post)
    now = datetime(2026, 12, 4, 13, tzinfo=SEOUL)
    result = await seed_spending_for_user(
        session, owner, now.date(), current_month_if_empty=True, as_of=now
    )
    assert result["created"] == len(posted) and result["months"] == ["2026-12"]
    assert expense_count > 0
    assert all(item["actor_id"] == owner for item in posted)
    assert all(item["occurred_at"] <= now for item in posted)
    assert all(
        item["occurred_at"].astimezone(SEOUL).month == 12
        for item in posted
        if item["kind"] != "FUNDING"
    )
    previous_count = len(posted)
    repeated = await seed_spending_for_user(
        session, owner, now.date(), current_month_if_empty=True, as_of=now
    )
    assert repeated["created"] == 0 and repeated["expense_count"] == expense_count
    assert len(posted) == previous_count
    session.commit.assert_not_awaited()
