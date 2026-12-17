"""Atomic double-entry posting with ordered locks and durable idempotency."""

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import Account, JournalEntry, LedgerRequest, Posting
from backend.database.repositories.accounts import IdempotencyConflict

MAX_AMOUNT = Decimal("99999999999999999999")
CLEARING_ID = UUID("52e89ae7-e460-41ed-bb5d-f16530f76649")


def parse_amount(value: str) -> Decimal:
    """Accept positive, whole KRW strings without rounding or float conversion."""
    if not isinstance(value, str) or re.fullmatch(r"[1-9][0-9]{0,19}", value) is None:
        raise ValueError("Amount must be a positive integer KRW string of at most 20 digits")
    return Decimal(value)


async def ensure_clearing_account(session: AsyncSession) -> UUID:
    await session.execute(text("SET LOCAL lock_timeout = '5s'"))
    await session.execute(
        insert(Account)
        .values(id=CLEARING_ID, kind="SYSTEM", display_name="개발용 가상 자금 상대계정")
        .on_conflict_do_nothing(index_elements=[Account.id])
    )
    account = await session.get(Account, CLEARING_ID)
    if account is None or account.kind != "SYSTEM" or account.owner_id is not None:
        raise RuntimeError("Development clearing account identifier is already occupied")
    return CLEARING_ID


async def post_movement(
    session: AsyncSession,
    *,
    actor_id: UUID,
    request_key: UUID,
    source_id: UUID,
    destination_id: UUID,
    amount: str,
    kind: Literal["FUNDING", "INCOME", "EXPENSE", "TRANSFER"],
    merchant: str,
    category: str,
    occurred_at: datetime | None = None,
    destination_account_number: str | None = None,
) -> tuple[int, dict[str, Any], bool]:
    """Caller commits success AND business rejections; exceptions must be rolled back."""
    money = parse_amount(amount)
    if destination_account_number is not None and (
        kind != "TRANSFER" or re.fullmatch(r"[0-9]{12}", destination_account_number) is None
    ):
        raise ValueError("Invalid destination account number")
    if source_id == destination_id and destination_account_number is None:
        raise ValueError("Source and destination must differ")
    if not merchant or len(merchant) > 100 or not category or len(category) > 40:
        raise ValueError("Invalid merchant or category")
    if occurred_at is not None and occurred_at.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware")
    fingerprint = hashlib.sha256(
        json.dumps(
            [
                str(source_id),
                destination_account_number or str(destination_id),
                amount,
                kind,
                merchant,
                category,
                occurred_at.isoformat() if occurred_at else None,
            ],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    await session.execute(text("SET LOCAL lock_timeout = '5s'"))
    await session.execute(text("SET LOCAL statement_timeout = '15s'"))
    reserved = await session.scalar(
        insert(LedgerRequest)
        .values(
            actor_id=actor_id,
            request_key=request_key,
            request_hash=fingerprint,
            response_status=503,
            response_body={},
        )
        .on_conflict_do_nothing(index_elements=[LedgerRequest.actor_id, LedgerRequest.request_key])
        .returning(LedgerRequest.request_key)
    )
    if reserved is None:
        previous = (
            await session.scalars(
                select(LedgerRequest).where(
                    LedgerRequest.actor_id == actor_id,
                    LedgerRequest.request_key == request_key,
                )
            )
        ).one()
        if previous.request_hash != fingerprint:
            raise IdempotencyConflict
        return previous.response_status, previous.response_body, True

    async def result(
        status: int, body: dict[str, Any], journal_id: UUID | None = None
    ) -> tuple[int, dict[str, Any], bool]:
        if kind == "TRANSFER":
            codes = {
                "Account not found": "ACCOUNT_NOT_FOUND",
                "Account is unavailable": "ACCOUNT_UNAVAILABLE",
                "Insufficient balance": "INSUFFICIENT_BALANCE",
                "Balance limit exceeded": "BALANCE_LIMIT_EXCEEDED",
                "Source and destination must differ": "SAME_ACCOUNT",
            }
            body = {**body, "operation": "TRANSFER"}
            if status >= 400:
                body["code"] = codes.get(str(body.get("detail")), "TRANSFER_REJECTED")
        await session.execute(
            update(LedgerRequest)
            .where(
                LedgerRequest.actor_id == actor_id,
                LedgerRequest.request_key == request_key,
            )
            .values(response_status=status, response_body=body, journal_id=journal_id)
        )
        return status, body, False

    if destination_account_number is not None:
        destination_id = await session.scalar(
            select(Account.id).where(
                Account.account_number == destination_account_number,
                Account.owner_id == actor_id,
                Account.kind == "CUSTOMER",
            )
        ) or UUID(int=0)
        if source_id == destination_id:
            return await result(422, {"detail": "Source and destination must differ"})

    rows = list(
        (
            await session.scalars(
                select(Account)
                .where(
                    Account.id.in_([source_id, destination_id]),
                )
                .order_by(Account.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    by_id = {row.id: row for row in rows}
    if len(rows) != 2:
        return await result(404, {"detail": "Account not found"})
    source, destination = by_id[source_id], by_id[destination_id]
    if kind in ("FUNDING", "INCOME"):
        allowed = (
            source.kind == "SYSTEM"
            and destination.kind == "CUSTOMER"
            and destination.owner_id == actor_id
        )
    elif kind == "EXPENSE":
        allowed = (
            source.kind == "CUSTOMER"
            and source.owner_id == actor_id
            and destination.kind == "SYSTEM"
        )
    else:
        allowed = all(row.kind == "CUSTOMER" and row.owner_id == actor_id for row in rows)
    if not allowed:
        return await result(404, {"detail": "Account not found"})
    if any(row.status != "ACTIVE" or row.currency != "KRW" for row in rows):
        return await result(409, {"detail": "Account is unavailable"})
    if source.kind == "CUSTOMER" and source.balance < money:
        return await result(409, {"detail": "Insufficient balance"})
    source_balance, destination_balance = source.balance - money, destination.balance + money
    if abs(source_balance) > MAX_AMOUNT or abs(destination_balance) > MAX_AMOUNT:
        return await result(409, {"detail": "Balance limit exceeded"})
    journal_id = uuid4()
    timestamp = occurred_at or datetime.now(UTC)
    session.add(
        JournalEntry(
            id=journal_id,
            actor_id=actor_id,
            kind=kind,
            merchant=merchant,
            category=category,
            occurred_at=timestamp,
        )
    )
    await session.flush()
    source.balance, destination.balance = source_balance, destination_balance
    session.add_all(
        [
            Posting(
                journal_id=journal_id,
                account_id=source_id,
                signed_amount=-money,
                balance_after=source_balance,
            ),
            Posting(
                journal_id=journal_id,
                account_id=destination_id,
                signed_amount=money,
                balance_after=destination_balance,
            ),
        ]
    )
    await session.flush()
    return await result(
        201,
        {
            "id": str(journal_id),
            "kind": kind,
            "amount": amount,
            "occurred_at": timestamp.isoformat(),
            "account_id": str(destination_id),
            "balance": str(destination_balance),
            **(
                {
                    "source_id": str(source.id),
                    "source_account_number": source.account_number,
                    "source_name": source.display_name,
                    "source_balance": str(source_balance),
                    "destination_id": str(destination.id),
                    "destination_account_number": destination.account_number,
                    "destination_name": destination.display_name,
                    "destination_balance": str(destination_balance),
                }
                if kind == "TRANSFER"
                else {}
            ),
        },
        journal_id,
    )
