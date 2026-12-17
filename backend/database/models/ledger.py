"""Immutable double-entry journals and durable mutation results."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.models.base import Base


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('FUNDING', 'INCOME', 'EXPENSE', 'TRANSFER', 'OPENING')", name="kind_allowed"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(16))
    merchant: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(40))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (
        CheckConstraint(
            "signed_amount != 0 AND signed_amount != 'NaN'::numeric", name="amount_valid"
        ),
    )
    journal_id: Mapped[UUID] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="RESTRICT"), primary_key=True
    )
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    signed_amount: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    balance_after: Mapped[Decimal] = mapped_column(Numeric(20, 0))


class LedgerRequest(Base):
    __tablename__ = "ledger_requests"
    actor_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    request_key: Mapped[UUID] = mapped_column(primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    journal_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="RESTRICT", deferrable=True, initially="DEFERRED")
    )
    response_status: Mapped[int] = mapped_column()
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FinancialProfile(Base):
    __tablename__ = "financial_profiles"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    display_name: Mapped[str] = mapped_column(String(60))
    occupation: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(500))
    synthetic: Mapped[bool] = mapped_column(server_default=text("false"))
