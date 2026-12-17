"""Repeatable synthetic spending for a selected existing development user."""

import argparse
import asyncio
import hashlib
from datetime import UTC, date, datetime
from typing import TypedDict
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.config import DatabaseSettings
from backend.database.models import Account, JournalEntry, Posting, User
from backend.database.repositories.ledger import ensure_clearing_account, post_movement
from backend.database.seed import SeedSettings
from backend.database.seed_persona import demo_events
from backend.database.session import Database


class SeedSpendingResult(TypedDict):
    created: int
    replayed: int
    accounts: int
    expense_count: int
    months: list[str]


def sample_id(user_id: UUID, name: str) -> UUID:
    return uuid5(user_id, f"spending-demo/v1/{name}")


async def seed_spending_for_user(
    session: AsyncSession,
    user_id: UUID,
    today: date,
    *,
    current_month_if_empty: bool = False,
    as_of: datetime | None = None,
) -> SeedSpendingResult:
    """Caller commits once; only dedicated sample accounts receive movements."""
    await session.execute(text("SET LOCAL lock_timeout = '5s'"))
    lock_key = int.from_bytes(
        hashlib.sha256(f"spending-demo:{user_id}".encode()).digest()[:8], "big", signed=True
    )
    await session.execute(select(func.pg_advisory_xact_lock(lock_key)))
    user = await session.get(User, user_id)
    if user is None or user.status != "ACTIVE" or user.role != "CUSTOMER":
        raise ValueError("Sample data requires an active customer")
    zone = ZoneInfo("Asia/Seoul")
    if current_month_if_empty:
        start = datetime(today.year, today.month, 1, tzinfo=zone)
        end = datetime(today.year + (today.month == 12), today.month % 12 + 1, 1, tzinfo=zone)
        count = await session.scalar(
            select(func.count())
            .select_from(Posting)
            .join(Account)
            .join(JournalEntry)
            .where(
                Account.owner_id == user_id,
                Account.kind == "CUSTOMER",
                JournalEntry.kind == "EXPENSE",
                JournalEntry.occurred_at >= start,
                JournalEntry.occurred_at < end,
            )
        )
        if count:
            return {
                "created": 0,
                "replayed": 0,
                "accounts": 0,
                "expense_count": int(count),
                "months": [today.strftime("%Y-%m")],
            }
    accounts: dict[str, UUID] = {}
    for name, label in [
        ("living", "샘플 생활비 통장"),
        ("saving", "샘플 저축 통장"),
        ("emergency", "샘플 비상금 통장"),
    ]:
        account_id = sample_id(user_id, f"account/{name}")
        await session.execute(
            insert(Account)
            .values(id=account_id, owner_id=user_id, display_name=label)
            .on_conflict_do_nothing(index_elements=[Account.id])
        )
        account = await session.get(Account, account_id)
        if (
            account is None
            or account.owner_id != user_id
            or account.kind != "CUSTOMER"
            or account.status != "ACTIVE"
            or account.currency != "KRW"
        ):
            raise ValueError("Sample account is unavailable or belongs to another identity")
        accounts[name] = account_id
    clearing = await ensure_clearing_account(session)
    created, replayed_count = 0, 0
    for name, amount in [("living", "900000"), ("saving", "1500000"), ("emergency", "600000")]:
        status, _, replayed = await post_movement(
            session,
            actor_id=user_id,
            request_key=sample_id(user_id, f"opening/{name}"),
            source_id=clearing,
            destination_id=accounts[name],
            amount=amount,
            kind="FUNDING",
            merchant="샘플 초기 가상 자금",
            category="개발용충전",
            occurred_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        if status != 201:
            raise ValueError("Sample opening funding was rejected")
        created += not replayed
        replayed_count += replayed
    events = demo_events(today, months=6, include_current=True, as_of=as_of)
    if current_month_if_empty:
        events = [
            event
            for event in events
            if event.occurred_at.astimezone(zone).strftime("%Y-%m") == today.strftime("%Y-%m")
        ]
    for event in events:
        status, _, replayed = await post_movement(
            session,
            actor_id=user_id,
            request_key=sample_id(user_id, f"event/{event.key}"),
            source_id=clearing if event.income else accounts["living"],
            destination_id=accounts["living"]
            if event.income
            else accounts["saving"]
            if event.saving
            else clearing,
            amount=event.amount,
            kind="INCOME" if event.income else "TRANSFER" if event.saving else "EXPENSE",
            merchant=event.merchant,
            category=event.category,
            occurred_at=event.occurred_at,
        )
        if status != 201:
            raise ValueError("Sample transaction was rejected")
        created += not replayed
        replayed_count += replayed
    return {
        "created": created,
        "replayed": replayed_count,
        "accounts": 3,
        "expense_count": sum(not event.income and not event.saving for event in events),
        "months": sorted(
            {event.occurred_at.astimezone(zone).strftime("%Y-%m") for event in events}
        ),
    }


async def main(email: str) -> None:
    if SeedSettings().environment != "development":
        raise RuntimeError("Sample spending creation is allowed only in development")
    database = Database(DatabaseSettings())
    try:
        async with database.session() as session:
            user_id = await session.scalar(
                select(User.id).where(User.email == email.strip().lower())
            )
            if user_id is None:
                raise ValueError("Create or select an existing customer account")
            now = datetime.now(ZoneInfo("Asia/Seoul"))
            result = await seed_spending_for_user(session, user_id, now.date(), as_of=now)
            await session.commit()
        print(
            f"Synthetic spending ready: new={result['created']}, "
            f"existing={result['replayed']}, expenses={result['expense_count']}; "
            f"months={','.join(result['months'])}"
        )
    finally:
        await database.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Add synthetic spending to sample accounts of an existing development user"
    )
    parser.add_argument("--email", required=True, help="Existing customer login email")
    arguments = parser.parse_args()
    try:
        asyncio.run(main(arguments.email))
    except SQLAlchemyError, OSError, TimeoutError, RuntimeError, ValueError:
        raise SystemExit(
            "Sample spending failed. Check development mode, customer and DB access. "
            "No partial data was committed."
        ) from None
