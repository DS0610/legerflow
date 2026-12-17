"""Data contracts for read-only spending analysis; no database dependencies."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True)
class ExpenseGroup:
    day: date
    category: str
    merchant: str
    amount: Decimal
    count: int
    maximum: Decimal

    def __post_init__(self) -> None:
        if (
            not self.amount.is_finite()
            or self.amount <= 0
            or self.amount != self.amount.to_integral_value()
            or self.count < 1
            or not self.maximum.is_finite()
            or self.maximum <= 0
            or self.maximum != self.maximum.to_integral_value()
            or self.maximum > self.amount
        ):
            raise ValueError("Expense aggregates must contain positive, whole KRW amounts")


@dataclass(frozen=True)
class AmountPoint:
    label: str
    amount: str
    count: int


@dataclass(frozen=True)
class CategoryPoint:
    category: str
    amount: str
    previous_amount: str
    share_percent: str


@dataclass(frozen=True)
class MerchantPoint:
    merchant: str
    amount: str
    count: int


@dataclass(frozen=True)
class Insight:
    title: str
    description: str
    tone: Literal["neutral", "increase", "decrease"] = "neutral"


@dataclass(frozen=True)
class SpendingReport:
    month: str
    as_of_date: str
    previous_month: str
    comparison_basis: Literal["full_month", "same_days", "unavailable"]
    elapsed_days: int
    comparison_days: int
    comparison_total: str
    total: str
    count: int
    average_transaction: str
    daily_average: str
    largest_transaction: str
    previous_total: str
    previous_count: int
    change_amount: str | None
    change_percent: str | None
    monthly: list[AmountPoint]
    daily: list[AmountPoint]
    categories: list[CategoryPoint]
    merchants: list[MerchantPoint]
    insights: list[Insight]
