"""Bounded conversation archives with summary, context and original exchanges."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.models.base import Base


class ChatSummary(Base):
    __tablename__ = "chat_summaries"
    __table_args__ = (
        CheckConstraint("turn_count > 0", name="positive_turn_count"),
        Index("ix_chat_summaries_owner_ended", "user_id", "ended_at", "conversation_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    conversation_id: Mapped[UUID] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    summary: Mapped[str] = mapped_column(Text)
    topics: Mapped[list[str]] = mapped_column(JSONB)
    periods: Mapped[list[str]] = mapped_column(JSONB)
    context: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    exchanges: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    summary_model: Mapped[str | None] = mapped_column(String(100))
    turn_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
