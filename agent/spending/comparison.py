"""Category change attribution and optional spending reductions, without budgets."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from agent.spending.analyzer import ratio
from agent.spending.models import ExpenseGroup, SpendingReport

ADJUSTABLE_CATEGORIES = frozenset({"카페", "쇼핑", "여가", "구독", "식비"})


@dataclass(frozen=True)
class CategoryComparison:
    category: str
    current_amount: str
    previous_amount: str
    change_amount: str | None
    change_percent: str | None
    increase_share_percent: str | None


@dataclass(frozen=True)
class CategoryChanges:
    available: bool
    direction: Literal["increase", "decrease", "unchanged", "unavailable"]
    gross_increase: str
    gross_decrease: str
    primary_driver: CategoryComparison | None
    increases: list[CategoryComparison]
    decreases: list[CategoryComparison]
    categories: list[CategoryComparison]


@dataclass(frozen=True)
class SavingScenario:
    category: str
    current_amount: str
    reduction_percent: int
    saving: str
    reduced_amount: str


def compare_categories(
    groups: list[ExpenseGroup], report: SpendingReport, *, today: date
) -> CategoryChanges:
    """Compare matching windows; positive shares use gross increases, not net change."""
    totals: dict[str, list[int]] = {}
    for group in groups:
        month = group.day.strftime("%Y-%m")
        if group.day > today or month not in (report.month, report.previous_month):
            continue
        if report.comparison_basis == "unavailable":
            continue
        if report.comparison_basis == "same_days" and group.day.day > report.comparison_days:
            continue
        index = 0 if month == report.month else 1
        totals.setdefault(group.category, [0, 0])[index] += int(group.amount)
    available = report.change_amount is not None
    gross_increase = sum(max(current - previous, 0) for current, previous in totals.values())
    gross_decrease = sum(max(previous - current, 0) for current, previous in totals.values())
    categories = [
        CategoryComparison(
            category,
            str(current),
            str(previous),
            str(current - previous) if available else None,
            ratio((current - previous) * 100, previous, 1) if available and previous else None,
            ratio((current - previous) * 100, gross_increase, 1)
            if available and current > previous
            else None,
        )
        for category, (current, previous) in sorted(
            totals.items(), key=lambda item: (-abs(item[1][0] - item[1][1]), item[0])
        )
    ]
    increases = sorted(
        (item for item in categories if item.change_amount and int(item.change_amount) > 0),
        key=lambda item: (-int(item.change_amount or "0"), item.category),
    )
    decreases = sorted(
        (item for item in categories if item.change_amount and int(item.change_amount) < 0),
        key=lambda item: (int(item.change_amount or "0"), item.category),
    )
    direction: Literal["increase", "decrease", "unchanged", "unavailable"] = "unavailable"
    primary = None
    if available:
        net = int(report.change_amount or "0")
        direction = "increase" if net > 0 else "decrease" if net < 0 else "unchanged"
        if net > 0 and increases:
            primary = increases[0]
        elif net < 0 and decreases:
            primary = decreases[0]
        elif increases:
            primary = increases[0]
    return CategoryChanges(
        available,
        direction,
        str(gross_increase) if available else "0",
        str(gross_decrease) if available else "0",
        primary,
        increases,
        decreases,
        categories,
    )


def reduction_scenarios(report: SpendingReport, changes: CategoryChanges) -> list[SavingScenario]:
    """Prioritize growing adjustable categories, using observed totals at 10% and 20%."""
    growth = {item.category: int(item.change_amount or "0") for item in changes.increases}
    selected = sorted(
        (item for item in report.categories if item.category in ADJUSTABLE_CATEGORIES),
        key=lambda item: (
            -growth.get(item.category, 0),
            -int(item.amount),
            item.category,
        ),
    )
    scenarios = []
    for item in selected:
        for percent in (10, 20):
            # Whole KRW, rounded down; no binary floating point or estimated returns.
            saving = int(item.amount) * percent // 100
            if saving:
                scenarios.append(
                    SavingScenario(
                        item.category,
                        item.amount,
                        percent,
                        str(saving),
                        str(int(item.amount) - saving),
                    )
                )
    return scenarios
