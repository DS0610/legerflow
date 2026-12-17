"""Comparable category attribution and integer-KRW hypothetical reductions."""

from dataclasses import asdict
from datetime import date
from decimal import Decimal

import pytest

from agent.report.facts import report_facts
from agent.spending import ExpenseGroup, SpendingReport, analyze_spending
from agent.spending.comparison import (
    CategoryChanges,
    CategoryComparison,
    compare_categories,
    reduction_scenarios,
)

TODAY = date(2026, 12, 4)


def group(month: str, category: str, amount: int, day: int = 2) -> ExpenseGroup:
    return ExpenseGroup(
        date.fromisoformat(f"{month}-{day:02d}"),
        category,
        "합성 소비처",
        Decimal(amount),
        1,
        Decimal(amount),
    )


def analyze(
    groups: list[ExpenseGroup],
    month: str = "2026-11",
    today: date = TODAY,
) -> tuple[SpendingReport, CategoryChanges]:
    report = analyze_spending(groups, month, today=today)
    return report, compare_categories(groups, report, today=today)


def facts_for(report: SpendingReport, changes: CategoryChanges) -> dict[str, str]:
    data = asdict(report)
    data["category_comparisons"] = [asdict(item) for item in changes.categories]
    data["change_drivers"] = asdict(changes)
    return report_facts(
        data, {"scenarios": [asdict(item) for item in reduction_scenarios(report, changes)]}
    )


def driver(changes: CategoryChanges) -> CategoryComparison:
    assert changes.primary_driver is not None
    return changes.primary_driver


def test_gross_increase_shares_do_not_use_net_change_when_decreases_offset_increases() -> None:
    data = [
        group("2026-10", "쇼핑", 100),
        group("2026-11", "쇼핑", 180),
        group("2026-10", "카페", 100),
        group("2026-11", "카페", 140),
        group("2026-10", "교통", 100),
        group("2026-11", "교통", 80),
    ]
    report, changes = analyze(data)
    assert report.change_amount == "100"
    assert changes.gross_increase == "120" and changes.gross_decrease == "20"
    assert driver(changes).category == "쇼핑"
    assert driver(changes).increase_share_percent == "66.7"
    assert sum(int(item.change_amount or "0") for item in changes.categories) == int(
        report.change_amount or "0"
    )
    facts = facts_for(report, changes)
    assert "증액 합계 120원" in facts["driver"] and "66.7%" in facts["driver"]


def test_removed_categories_are_included_and_a_new_category_has_no_percentage() -> None:
    report, changes = analyze(
        [
            group("2026-10", "건강", 100),
            group("2026-11", "카페", 50),
        ]
    )
    assert changes.direction == "decrease" and driver(changes).category == "건강"
    cafe = next(item for item in changes.categories if item.category == "카페")
    assert cafe.change_amount == "50" and cafe.change_percent is None
    assert "소비 감소" in facts_for(report, changes)["driver"]


def test_equal_total_can_hide_opposing_category_changes() -> None:
    report, changes = analyze(
        [
            group("2026-10", "식비", 100),
            group("2026-11", "식비", 150),
            group("2026-10", "쇼핑", 100),
            group("2026-11", "쇼핑", 50),
        ]
    )
    assert report.change_amount == "0" and changes.direction == "unchanged"
    assert changes.gross_increase == changes.gross_decrease == "50"
    assert "서로 상쇄" in facts_for(report, changes)["driver"]


def test_unchanged_categories_do_not_invent_a_driver() -> None:
    report, changes = analyze([group("2026-10", "카페", 100), group("2026-11", "카페", 100)])
    assert changes.primary_driver is None and not changes.increases and not changes.decreases
    assert changes.categories[0].change_percent == "0.0"
    assert "변동이 없습니다" in facts_for(report, changes)["driver"]


def test_no_previous_records_do_not_turn_current_spending_into_a_claimed_increase() -> None:
    report, changes = analyze([group("2026-11", "카페", 100)])
    assert not changes.available and changes.primary_driver is None
    assert changes.categories[0].change_amount is None
    assert changes.categories[0].change_percent is None
    assert not changes.increases and not changes.decreases
    assert "기록이 부족" in facts_for(report, changes)["driver"]


def test_partial_month_compares_equal_days_but_reductions_use_whole_observed_spending() -> None:
    report, changes = analyze(
        [
            group("2026-02", "카페", 100, 28),
            group("2026-03", "카페", 150, 28),
            group("2026-03", "카페", 1000, 30),
            group("2026-03", "카페", 9000, 31),
        ],
        month="2026-03",
        today=date(2026, 3, 30),
    )
    assert report.total == "1150" and report.comparison_days == 28
    assert driver(changes).current_amount == "150"
    assert driver(changes).change_amount == "50"
    scenarios = reduction_scenarios(report, changes)
    assert scenarios[0].current_amount == "1150" and scenarios[0].saving == "115"
    assert scenarios[1].saving == "230" and scenarios[1].reduced_amount == "920"
    assert "관측 30일" in facts_for(report, changes)["saving_options"]


def test_full_months_compare_whole_months_even_when_their_lengths_differ() -> None:
    report, changes = analyze(
        [
            group("2026-02", "카페", 100, 28),
            group("2026-03", "카페", 150, 31),
        ],
        month="2026-03",
        today=date(2026, 4, 1),
    )
    assert report.comparison_basis == "full_month"
    assert driver(changes).current_amount == "150" and driver(changes).change_amount == "50"


def test_growing_adjustable_category_is_prioritized_over_larger_stable_spending() -> None:
    report, changes = analyze(
        [
            group("2026-10", "식비", 100000),
            group("2026-11", "식비", 100100),
            group("2026-10", "카페", 100),
            group("2026-11", "카페", 5100),
        ]
    )
    assert reduction_scenarios(report, changes)[0].category == "카페"


@pytest.mark.parametrize("amount", [1, 9, 15, 9007199254740993, 99999999999999999999])
def test_reductions_preserve_whole_won_precision_and_do_not_add_scenarios_together(
    amount: int,
) -> None:
    report, changes = analyze([group("2026-11", "카페", amount)])
    for scenario in reduction_scenarios(report, changes):
        assert scenario.reduction_percent in (10, 20)
        assert int(scenario.saving) == amount * scenario.reduction_percent // 100
        assert int(scenario.reduced_amount) + int(scenario.saving) == amount
        assert int(scenario.saving) > 0


def test_essential_only_spending_does_not_force_a_reduction() -> None:
    report, changes = analyze([group("2026-10", "주거", 100), group("2026-11", "주거", 150)])
    assert driver(changes).category == "주거"
    assert reduction_scenarios(report, changes) == []
    assert "절약 금액을 제시하지 않았습니다" in facts_for(report, changes)["saving_options"]


def test_empty_and_future_months_have_no_fabricated_driver_or_reduction() -> None:
    for month in ("2026-11", "2027-01"):
        report, changes = analyze([], month=month)
        assert not changes.available and changes.primary_driver is None
        assert not changes.categories and reduction_scenarios(report, changes) == []
        assert "0원" in facts_for(report, changes)["total"]
