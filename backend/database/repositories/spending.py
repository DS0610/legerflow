"""Build owner-scoped expense aggregates before handing data to the spending agent."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agent.spending import ExpenseGroup
from backend.database.models import Account, JournalEntry, Posting


async def expense_groups(
    session: AsyncSession,
    user_id: UUID,
    start: datetime,
    end: datetime,
    today: date,
    account_id: UUID | None = None,
) -> list[ExpenseGroup]:
    day = func.timezone("Asia/Seoul", JournalEntry.occurred_at).cast(Date)
    rows = (
        await session.execute(
            select(
                day,
                JournalEntry.category,
                JournalEntry.merchant,
                func.sum(-Posting.signed_amount),
                func.count(),
                func.max(-Posting.signed_amount),
            )
            .select_from(Posting)
            .join(Account, Posting.account_id == Account.id)
            .join(JournalEntry, Posting.journal_id == JournalEntry.id)
            .where(
                Account.owner_id == user_id,
                Account.kind == "CUSTOMER",
                JournalEntry.kind == "EXPENSE",
                Posting.signed_amount < 0,
                JournalEntry.occurred_at >= start,
                JournalEntry.occurred_at < end,
                day <= today,
                *([Account.id == account_id] if account_id is not None else []),
            )
            .group_by(day, JournalEntry.category, JournalEntry.merchant)
        )
    ).all()
    return [ExpenseGroup(*row) for row in rows]
