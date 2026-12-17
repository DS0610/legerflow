"""Explicit read-only plans and answer facts; no credentials or database access."""

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from agent.spending import SpendingReport

Topic = Literal[
    "faq",
    "refusal",
    "action",
    "summary",
    "balance",
    "accounts",
    "profile",
    "income",
    "funding",
    "expense",
    "net_income",
    "categories",
    "merchants",
    "daily",
    "monthly",
    "comparison",
    "transactions",
]


@dataclass(frozen=True)
class QuestionPlan:
    topic: Topic
    month: str
    category: str | None = None
    merchant: str | None = None
    day: int | None = None
    direction: Literal["all", "in", "out"] = "all"
    minimum: str | None = None
    maximum: str | None = None
    limit: int = 10
    account_id: str | None = None


@dataclass(frozen=True)
class AccountFact:
    id: str
    name: str
    number: str
    balance: str
    status: str


@dataclass(frozen=True)
class TransactionFact:
    day: date
    merchant: str
    category: str
    amount: str
    kind: str
    account_name: str


@dataclass(frozen=True)
class PersonalFacts:
    accounts: list[AccountFact]
    total_balance: str
    income: str = "0"
    expense: str = "0"
    funding: str = "0"
    net_income: str = "0"
    profile_name: str | None = None
    occupation: str | None = None
    profile_description: str | None = None
    synthetic_profile: bool = False
    email: str | None = None
    role: str = "CUSTOMER"
    member_since: str = ""
    report: SpendingReport | None = None
    transactions: list[TransactionFact] = field(default_factory=list)
    transaction_count: int = 0
    transaction_total: str = "0"


@dataclass(frozen=True)
class DataAnswer:
    kind: Literal["data", "faq", "notice"]
    paragraphs: list[str]
    link: dict[str, str]
    month: str
    topic: Topic
    category: str | None
    merchant: str | None
    source: str
    as_of: str
