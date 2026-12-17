"""Money validation and reproducible synthetic spending, without a live database."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

import pytest

from backend.api.routes.ledger import FundingRequest, month_bounds
from backend.database.repositories.ledger import parse_amount
from backend.database.seed_persona import demo_events


@pytest.mark.parametrize(
    "value",
    [
        "0",
        "-1",
        "1.5",
        "01",
        "1e3",
        "NaN",
        "Infinity",
        " 1",
        "1 ",
        "１",
        "100000000000000000000",
        1,
        1.0,
        True,
        None,
    ],
)
def test_rejects_invalid_amounts(value):
    with pytest.raises(ValueError):
        parse_amount(value)


def test_preserves_precision_and_enforces_development_limit():
    assert parse_amount("99999999999999999999") == Decimal("99999999999999999999")
    from uuid import uuid4

    from pydantic import ValidationError

    assert FundingRequest(account_id=str(uuid4()), amount="10000000").amount == "10000000"
    for value in ["10000001", 100, 1.5]:
        with pytest.raises(ValidationError):
            FundingRequest(account_id=str(uuid4()), amount=value)


def test_persona_is_stable_has_no_future_spending_and_balances_stay_positive():
    today = date(2026, 12, 3)
    events = demo_events(today)
    assert events == demo_events(today)
    assert len({event.key for event in events}) == len(events)
    assert {event.occurred_at.month for event in events} == {9, 10, 11}
    assert all(event.occurred_at.date() < today for event in events)
    balances = {"living": Decimal(900000), "saving": Decimal(1500000)}
    monthly_income = defaultdict(int)
    categories = set()
    for event in events:
        money = parse_amount(event.amount)
        if event.income:
            balances["living"] += money
            monthly_income[event.occurred_at.month] += int(money)
        else:
            balances["living"] -= money
            if event.saving:
                balances["saving"] += money
            else:
                categories.add(event.category)
        assert balances["living"] >= 0
    assert list(monthly_income.values()) == [3400000] * 3
    assert len(categories) >= 8
    assert balances["saving"] == 3900000


def test_month_boundaries_use_korean_time_and_cross_years():
    month, start, end = month_bounds("2026-12")
    assert month == "2026-12"
    assert start.isoformat() == "2026-11-30T15:00:00+00:00"
    assert end.isoformat() == "2026-12-31T15:00:00+00:00"
    assert month_bounds("2024-02")[2].day == 29


@pytest.mark.parametrize("value", ["2026-13", "2026-00", "2026-1", "0000-01", "9999-12"])
def test_invalid_month(value):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        month_bounds(value)
    assert error.value.status_code == 422


@pytest.mark.parametrize("environment", ["test", "production"])
@pytest.mark.asyncio
async def test_persona_cli_is_blocked_outside_development(monkeypatch, environment):
    from unittest.mock import Mock

    from backend.database import seed_persona

    monkeypatch.setenv("APP_ENVIRONMENT", environment)
    database = Mock(side_effect=AssertionError("Must not access DB"))
    monkeypatch.setattr(seed_persona, "Database", database)
    with pytest.raises(RuntimeError):
        await seed_persona.main()
    database.assert_not_called()


def test_six_month_sample_spending_is_stable_and_has_a_positive_running_balance():
    events = demo_events(date(2026, 12, 3), months=6)
    assert events == demo_events(date(2026, 12, 3), months=6)
    assert {event.occurred_at.month for event in events} == {6, 7, 8, 9, 10, 11}
    assert len({event.key for event in events}) == len(events)
    balance = Decimal(900000)
    for event in events:
        balance += Decimal(event.amount) if event.income else -Decimal(event.amount)
        assert balance >= 0


@pytest.mark.parametrize("environment", ["test", "production"])
@pytest.mark.asyncio
async def test_spending_seed_cli_blocks_non_development(monkeypatch, environment):
    from unittest.mock import Mock

    from backend.database import seed_spending

    monkeypatch.setenv("APP_ENVIRONMENT", environment)
    database = Mock(side_effect=AssertionError("Must not access DB"))
    monkeypatch.setattr(seed_spending, "Database", database)
    with pytest.raises(RuntimeError):
        await seed_spending.main("synthetic@example.invalid")
    database.assert_not_called()
