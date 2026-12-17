"""Read-only transaction listing; all predicates retain the authenticated owner scope."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy import Select, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import Account, JournalEntry, Posting


@dataclass(frozen=True)
class HistoryFilter:
    start: datetime | None = None
    end: datetime | None = None
    direction: Literal["all", "in", "out"] = "all"
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    merchant: str = ""


def history_statement(
    user_id: UUID,
    filters: HistoryFilter,
    account_id: UUID | None = None,
    before: tuple[datetime, UUID, UUID] | None = None,
) -> Select[JournalEntry, Posting, Account]:
    query = (
        select(JournalEntry, Posting, Account)
        .select_from(Posting)
        .join(Account, Posting.account_id == Account.id)
        .join(JournalEntry, Posting.journal_id == JournalEntry.id)
        .where(Account.owner_id == user_id, Account.kind == "CUSTOMER")
    )
    if account_id is not None:
        query = query.where(Account.id == account_id)
    if filters.start:
        query = query.where(JournalEntry.occurred_at >= filters.start)
    if filters.end:
        query = query.where(JournalEntry.occurred_at < filters.end)
    if filters.direction != "all":
        query = query.where(
            Posting.signed_amount > 0 if filters.direction == "in" else Posting.signed_amount < 0
        )
    if filters.minimum is not None:
        query = query.where(func.abs(Posting.signed_amount) >= filters.minimum)
    if filters.maximum is not None:
        query = query.where(func.abs(Posting.signed_amount) <= filters.maximum)
    if filters.merchant:
        literal = filters.merchant.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(JournalEntry.merchant.ilike(f"%{literal}%", escape="\\"))
    if before:
        query = query.where(
            tuple_(JournalEntry.occurred_at, JournalEntry.id, Account.id) < tuple_(*before)
        )
    return query.order_by(
        JournalEntry.occurred_at.desc(), JournalEntry.id.desc(), Account.id.desc()
    )


async def list_history(
    session: AsyncSession,
    user_id: UUID,
    filters: HistoryFilter,
    limit: int,
    account_id: UUID | None = None,
    before: tuple[datetime, UUID, UUID] | None = None,
) -> list[tuple[JournalEntry, Posting, Account]]:
    rows = (
        await session.execute(history_statement(user_id, filters, account_id, before).limit(limit))
    ).all()
    return [(journal, posting, account) for journal, posting, account in rows]
