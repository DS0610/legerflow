"""Account persistence; callers own the transaction boundary."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import Account
from backend.database.models.account_opening import AccountOpening


class IdempotencyConflict(Exception):
    """A request key was already used with different parameters."""


async def open_account(
    session: AsyncSession, user_id: UUID, request_key: UUID, request_hash: str
) -> tuple[dict[str, object], bool]:
    account_id, now = uuid4(), datetime.now(UTC)
    body: dict[str, object] = {
        "id": str(account_id),
        "currency": "KRW",
        "status": "ACTIVE",
        "balance": "0",
        "created_at": now.isoformat(),
    }
    inserted = await session.scalar(
        insert(AccountOpening)
        .values(
            user_id=user_id,
            request_key=request_key,
            request_hash=request_hash,
            account_id=account_id,
            response_body=body,
        )
        .on_conflict_do_nothing(index_elements=[AccountOpening.user_id, AccountOpening.request_key])
        .returning(AccountOpening.request_key)
    )
    if inserted is None:
        # PostgreSQL waits for a concurrent winning INSERT before resolving its conflict.
        previous = (
            await session.scalars(
                select(AccountOpening).where(
                    AccountOpening.user_id == user_id, AccountOpening.request_key == request_key
                )
            )
        ).one()
        if previous.request_hash != request_hash:
            raise IdempotencyConflict
        return previous.response_body, True
    account = Account(
        id=account_id,
        owner_id=user_id,
        kind="CUSTOMER",
        currency="KRW",
        status="ACTIVE",
        balance=Decimal(0),
        created_at=now,
    )
    session.add(account)
    await session.flush()
    body["account_number"] = account.account_number
    account.display_name = f"나의 통장 · {account.account_number[-4:]}"
    body["display_name"] = account.display_name
    await session.flush()
    await session.execute(
        update(AccountOpening)
        .where(AccountOpening.user_id == user_id, AccountOpening.request_key == request_key)
        .values(response_body=body)
    )
    # Deferred FK ensures neither a dangling result nor a duplicate account can commit.
    return body, False


async def list_owned_accounts(
    session: AsyncSession,
    user_id: UUID,
    limit: int,
    before: tuple[datetime, UUID] | None = None,
) -> list[Account]:
    query = select(Account).where(Account.owner_id == user_id, Account.kind == "CUSTOMER")
    if before:
        query = query.where(tuple_(Account.created_at, Account.id) < tuple_(*before))
    return list(
        (
            await session.scalars(
                query.order_by(Account.created_at.desc(), Account.id.desc()).limit(limit)
            )
        ).all()
    )


async def find_owned_account(
    session: AsyncSession, user_id: UUID, account_id: UUID
) -> Account | None:
    return await session.scalar(
        select(Account).where(
            Account.id == account_id, Account.owner_id == user_id, Account.kind == "CUSTOMER"
        )
    )


async def rename_owned_account(
    session: AsyncSession, user_id: UUID, account_id: UUID, display_name: str
) -> Account | None:
    """Change only the name, atomically checking customer account ownership."""
    return await session.scalar(
        update(Account)
        .where(Account.id == account_id, Account.owner_id == user_id, Account.kind == "CUSTOMER")
        .values(display_name=display_name)
        .returning(Account)
        .execution_options(populate_existing=True)
    )
