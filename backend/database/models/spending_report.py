"""Versioned personal spending reports and short-lived generation claims."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.models.base import Base


class SpendingReportRecord(Base):
    __tablename__ = "spending_reports"
    __table_args__ = (
        CheckConstraint("status IN ('generated', 'fallback', 'disabled')", name="valid_status"),
        Index("ix_spending_reports_owner_month", "user_id", "month", "generated_at", "id"),
        Index("ix_spending_reports_fingerprint", "user_id", "month", "fingerprint", "generated_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    month: Mapped[str] = mapped_column(String(7))
    fingerprint: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16))
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReportGenerationClaim(Base):
    __tablename__ = "spending_report_claims"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    variant: Mapped[str] = mapped_column(String(64), primary_key=True)
    token: Mapped[UUID]
    lease_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
