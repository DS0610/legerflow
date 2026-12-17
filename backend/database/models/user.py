"""Local login credentials with nullable identity fields retained for existing rows."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.models.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("auth_issuer", "auth_subject"),
        UniqueConstraint("email"),
        CheckConstraint("email = lower(btrim(email))", name="email_normalized"),
        CheckConstraint("length(email) > 0", name="email_not_blank"),
        CheckConstraint("length(password_hash) > 0", name="password_hash_not_blank"),
        CheckConstraint(
            "(email IS NULL) = (password_hash IS NULL)", name="local_credentials_paired"
        ),
        CheckConstraint(
            "(auth_issuer IS NULL) = (auth_subject IS NULL)", name="legacy_identity_paired"
        ),
        CheckConstraint("email IS NOT NULL OR auth_issuer IS NOT NULL", name="identity_required"),
        CheckConstraint("length(btrim(auth_issuer)) > 0", name="auth_issuer_not_blank"),
        CheckConstraint("length(btrim(auth_subject)) > 0", name="auth_subject_not_blank"),
        CheckConstraint("role IN ('CUSTOMER', 'OPERATOR', 'AUDITOR')", name="role_allowed"),
        CheckConstraint("status IN ('ACTIVE', 'SUSPENDED', 'CLOSED')", name="status_allowed"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    email: Mapped[str | None] = mapped_column(String(254))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    auth_issuer: Mapped[str | None] = mapped_column(String(255))
    auth_subject: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), server_default=text("'CUSTOMER'"))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'ACTIVE'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
