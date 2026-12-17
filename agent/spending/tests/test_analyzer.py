"""Exact spending metrics, missing data and fair partial-month comparisons."""

from datetime import date
from decimal import Decimal

import pytest

from agent.spending import ExpenseGroup, analyze_spending


def group(
    day: str,
    amount: str,
    category: str = "식비",
    merchant: str = "가상 식당",
    count: int = 1,
    maximum: str | None = None,
) -> ExpenseGroup:
    return ExpenseGroup(
        date.fromisoformat(day),
        category,
        merchant,
        Decimal(amount),
        count,
        Decimal(maximum or amount),
    )


def test_full_month_totals_zero_days_and_rankings_are_consistent() -> None:
    groups = [
        group("2026-11-01", "10000"),
        group("2026-11-02", "30000", "장보기", "가상 마트", 2, "20000"),
        group("2026-10-01", "20000"),
    ]
    report = analyze_spending(groups, "2026-11", today=date(2026, 12, 3))
    assert report.total == "40000" and report.count == 3
    assert report.previous_total == "20000"
    assert report.change_amount == "20000" and report.change_percent == "100.0"
    assert report.average_transaction == "13333"
    assert report.daily_average == "1333"
    assert report.largest_transaction == "20000"
    assert (
        report.categories[0].category == "장보기" and report.categories[0].share_percent == "75.0"
    )
    assert report.merchants[0].merchant == "가상 마트"
    assert len(report.monthly) == 6 and report.monthly[0].label == "2026-06"
    assert len(report.daily) == 30 and report.daily[2].amount == "0"
    assert sum(int(point.amount) for point in report.daily) == int(report.total)
    assert sum(int(point.amount) for point in report.categories) == int(report.total)
    assert len(groups) == 3


def test_partial_month_compares_only_the_same_elapsed_days_and_excludes_future_records() -> None:
    report = analyze_spending(
        [
            group("2026-12-02", "150"),
            group("2026-12-05", "900"),
            group("2026-11-02", "100"),
            group("2026-11-20", "1000"),
        ],
        "2026-12",
        today=date(2026, 12, 3),
    )
    assert report.total == "150" and report.previous_total == "100"
    assert report.change_percent == "50.0"
    assert report.comparison_basis == "same_days" and report.comparison_days == 3
    assert len(report.daily) == 3 and report.daily_average == "50"


def test_shorter_previous_month_uses_the_same_window_in_both_months() -> None:
    report = analyze_spending(
        [
            group("2026-03-28", "40"),
            group("2026-03-29", "20"),
            group("2026-02-28", "30"),
        ],
        "2026-03",
        today=date(2026, 3, 30),
    )
    assert report.total == "60" and report.comparison_total == "40"
    assert report.comparison_days == 28
    assert report.change_amount == "10" and report.change_percent == "33.3"
    assert report.daily_average == "2"


def test_missing_previous_data_does_not_invent_a_change_percentage() -> None:
    report = analyze_spending([group("2026-11-01", "300")], "2026-11", today=date(2026, 12, 3))
    assert report.change_amount is None and report.change_percent is None
    assert report.previous_count == 0
    assert "기록이 부족" in report.insights[0].title


def test_empty_month_has_zero_metrics_and_no_fabricated_insights() -> None:
    report = analyze_spending([], "2026-11", today=date(2026, 12, 3))
    assert report.total == report.average_transaction == report.largest_transaction == "0"
    assert report.categories == []
    assert report.merchants == []
    assert len(report.daily) == 30
    assert len(report.insights) == 1 and report.insights[0].title == "소비 기록이 없어요"


def test_future_month_is_not_compared_with_a_partially_observed_previous_month() -> None:
    report = analyze_spending([group("2026-12-01", "100")], "2027-01", today=date(2026, 12, 3))
    assert report.comparison_basis == "unavailable" and report.change_percent is None
    assert report.daily == [] and report.elapsed_days == 0


def test_large_krw_amounts_keep_all_digits_and_half_up_rounding() -> None:
    report = analyze_spending(
        [group("2026-11-01", "99999999999999999999"), group("2026-11-02", "2")],
        "2026-11",
        today=date(2026, 12, 3),
    )
    assert report.total == "100000000000000000001"
    assert report.average_transaction == "50000000000000000001"
    assert report.categories[0].amount == report.total


def test_leap_year_and_year_boundary_months() -> None:
    report = analyze_spending([], "2024-02", today=date(2024, 3, 1))
    assert len(report.daily) == 29
    assert report.monthly[0].label == "2023-09"
    assert analyze_spending([], "2026-01", today=date(2026, 2, 1)).previous_month == "2025-12"


@pytest.mark.parametrize(
    "amount,maximum,count",
    [("NaN", "1", 1), ("-1", "1", 1), ("1.5", "1", 1), ("1", "2", 1), ("1", "1", 0)],
)
def test_agent_rejects_invalid_expense_aggregates(amount: str, maximum: str, count: int) -> None:
    with pytest.raises(ValueError):
        group("2026-11-01", amount, count=count, maximum=maximum)
