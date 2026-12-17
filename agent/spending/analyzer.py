"""Deterministic spending agent: consumes scoped expense aggregates and returns a dashboard."""

import calendar
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Literal

from agent.spending.insights import build_insights
from agent.spending.models import (
    AmountPoint,
    CategoryPoint,
    ExpenseGroup,
    MerchantPoint,
    SpendingReport,
)


def offset_month(month: str, offset: int) -> str:
    year, number = (int(part) for part in month.split("-"))
    year, index = divmod(year * 12 + number - 1 + offset, 12)
    return f"{year:04d}-{index + 1:02d}"


def ratio(numerator: int, denominator: int, places: int = 0) -> str:
    if denominator <= 0:
        return "0"
    with localcontext() as context:
        context.prec = max(28, len(str(abs(numerator))) + len(str(denominator)) + places + 8)
        return str(
            (Decimal(numerator) / Decimal(denominator)).quantize(
                Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP
            )
        )


def analyze_spending(groups: list[ExpenseGroup], month: str, *, today: date) -> SpendingReport:
    year, number = (int(part) for part in month.split("-"))
    if not 1970 <= year <= 9998 or not 1 <= number <= 12 or f"{year:04d}-{number:02d}" != month:
        raise ValueError("Invalid analysis month")
    days = calendar.monthrange(year, number)[1]
    first = date(year, number, 1)
    elapsed = 0 if first > today else min(days, (today - first).days + 1)
    partial = elapsed < days
    previous = offset_month(month, -1)
    prior_year, prior_month = (int(part) for part in previous.split("-"))
    prior_days = calendar.monthrange(prior_year, prior_month)[1]
    cutoff = min(elapsed, prior_days) if partial else prior_days
    months = [offset_month(month, offset) for offset in range(-5, 1)]
    monthly_amount: dict[str, int] = defaultdict(int)
    monthly_count: dict[str, int] = defaultdict(int)
    daily_amount: dict[int, int] = defaultdict(int)
    daily_count: dict[int, int] = defaultdict(int)
    categories: dict[str, int] = defaultdict(int)
    previous_categories: dict[str, int] = defaultdict(int)
    merchants: dict[str, int] = defaultdict(int)
    merchant_counts: dict[str, int] = defaultdict(int)
    prior_total, prior_count, maximum, comparison_total = 0, 0, 0, 0
    for group in groups:
        if group.day > today:
            continue
        group_month = group.day.strftime("%Y-%m")
        if group_month not in months:
            continue
        amount = int(group.amount)
        monthly_amount[group_month] += amount
        monthly_count[group_month] += group.count
        if group_month == previous and group.day.day <= cutoff:
            prior_total += amount
            prior_count += group.count
            previous_categories[group.category] += amount
        if group_month != month:
            continue
        daily_amount[group.day.day] += amount
        if not partial or group.day.day <= cutoff:
            comparison_total += amount
        daily_count[group.day.day] += group.count
        categories[group.category] += amount
        merchants[group.merchant] += amount
        merchant_counts[group.merchant] += group.count
        maximum = max(maximum, int(group.maximum))
    total, count = monthly_amount[month], monthly_count[month]
    change = comparison_total - prior_total if prior_count and elapsed else None
    percent = ratio(change * 100, prior_total, 1) if change is not None else None
    category_points = [
        CategoryPoint(key, str(value), str(previous_categories[key]), ratio(value * 100, total, 1))
        for key, value in sorted(categories.items(), key=lambda item: (-item[1], item[0]))
    ]
    merchant_points = [
        MerchantPoint(key, str(value), merchant_counts[key])
        for key, value in sorted(merchants.items(), key=lambda item: (-item[1], item[0]))[:5]
    ]
    basis: Literal["full_month", "same_days", "unavailable"] = (
        "unavailable" if not elapsed else "same_days" if partial else "full_month"
    )
    return SpendingReport(
        month=month,
        as_of_date=today.isoformat(),
        previous_month=previous,
        comparison_basis=basis,
        elapsed_days=elapsed,
        comparison_days=cutoff,
        comparison_total=str(comparison_total),
        total=str(total),
        count=count,
        average_transaction=ratio(total, count),
        daily_average=ratio(total, elapsed),
        largest_transaction=str(maximum),
        previous_total=str(prior_total),
        previous_count=prior_count,
        change_amount=str(change) if change is not None else None,
        change_percent=percent,
        monthly=[
            AmountPoint(item, str(monthly_amount[item]), monthly_count[item]) for item in months
        ],
        daily=[
            AmountPoint(f"{month}-{day:02d}", str(daily_amount[day]), daily_count[day])
            for day in range(1, elapsed + 1)
        ],
        categories=category_points,
        merchants=merchant_points,
        insights=build_insights(
            count=count,
            change=change,
            change_percent=percent,
            categories=category_points,
            merchants=merchant_points,
            partial=partial,
        ),
    )
