"""Customer and system KRW accounts; money movement is implemented later."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Sequence, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.models.base import Base

ACCOUNT_NUMBER_SEQUENCE = Sequence(
    "account_number_seq",
    start=100_000_000_000,
    maxvalue=999_999_999_999,
    cycle=False,
    metadata=Base.metadata,
)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("kind IN ('CUSTOMER', 'SYSTEM')", name="kind_allowed"),
        CheckConstraint("currency = 'KRW'", name="currency_krw"),
        CheckConstraint("status IN ('ACTIVE', 'FROZEN', 'CLOSED')", name="status_allowed"),
        CheckConstraint(
            "(kind = 'CUSTOMER' AND owner_id IS NOT NULL) OR "
            "(kind = 'SYSTEM' AND owner_id IS NULL)",
            name="owner_matches_kind",
        ),
        CheckConstraint("kind = 'SYSTEM' OR balance >= 0", name="customer_balance_nonnegative"),
        CheckConstraint("balance != 'NaN'::numeric", name="balance_finite"),
        CheckConstraint("account_number ~ '^[0-9]{12}$'", name="account_number_digits"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    account_number: Mapped[str] = mapped_column(
        String(12), unique=True, server_default=text("nextval('account_number_seq')::text")
    )
    display_name: Mapped[str | None] = mapped_column(String(60))
    owner_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16), server_default=text("'CUSTOMER'"))
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'KRW'"))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'ACTIVE'"))
    balance: Mapped[Decimal] = mapped_column(Numeric(20, 0), server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
