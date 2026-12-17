"""Owner-scoped transaction history, spending summaries and development funding."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictStr, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from agent.spending import analyze_spending, offset_month
from backend.api.auth.dependencies import NO_STORE, CurrentUser
from backend.api.dependencies import DatabaseSession
from backend.api.history_filters import HistoryQuery, decode_history_cursor, encode_history_cursor
from backend.api.routes.accounts import unavailable
from backend.database.models import Account, FinancialProfile, JournalEntry, LedgerRequest, Posting
from backend.database.repositories.accounts import IdempotencyConflict, find_owned_account
from backend.database.repositories.history import list_history
from backend.database.repositories.ledger import (
    ensure_clearing_account,
    parse_amount,
    post_movement,
)
from backend.database.repositories.spending import expense_groups
from backend.database.seed_spending import seed_spending_for_user

router = APIRouter(tags=["ledger"])
SEOUL = ZoneInfo("Asia/Seoul")


def development_only(request: Request) -> None:
    if request.app.state.settings.environment != "development":
        raise HTTPException(404, "Not found", headers=NO_STORE)


class FundingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: UUID
    amount: StrictStr

    @field_validator("amount")
    @classmethod
    def valid_amount(cls, value: str) -> str:
        if parse_amount(value) > 10_000_000:
            raise ValueError("Development funding limit is 10000000 KRW per request")
        return value


def month_bounds(month: str | None) -> tuple[str, datetime, datetime]:
    if month is None:
        month = datetime.now(SEOUL).strftime("%Y-%m")
    try:
        start = datetime.strptime(month, "%Y-%m").replace(tzinfo=SEOUL)
        if start.year < 1970 or start.year > 9998 or start.strftime("%Y-%m") != month:
            raise ValueError
        end = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=SEOUL)
    except ValueError:
        raise HTTPException(422, "Invalid month", headers=NO_STORE) from None
    return month, start.astimezone(UTC), end.astimezone(UTC)


@router.get("/capabilities")
async def capabilities(request: Request, user: CurrentUser, response: Response) -> dict[str, bool]:
    response.headers.update(NO_STORE)
    development = request.app.state.settings.environment == "development"
    return {"development_funding": development, "development_demo_data": development}


class DemoSpendingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_month_if_empty: bool = False


@router.post("/development/demo-data", dependencies=[Depends(development_only)])
async def create_demo_spending(
    payload: DemoSpendingRequest,
    user: CurrentUser,
    session: DatabaseSession,
) -> JSONResponse:
    try:
        now = datetime.now(SEOUL)
        result = await seed_spending_for_user(
            session,
            user.id,
            now.date(),
            current_month_if_empty=payload.current_month_if_empty,
            as_of=now,
        )
        await session.commit()
    except ValueError:
        await session.rollback()
        raise HTTPException(
            409, "Sample data cannot be generated for this account", headers=NO_STORE
        ) from None
    except SQLAlchemyError, OSError, TimeoutError:
        await session.rollback()
        raise unavailable() from None
    return JSONResponse(result, status_code=201 if result["created"] else 200, headers=NO_STORE)


@router.post("/development/funding", dependencies=[Depends(development_only)])
async def fund_account(
    payload: FundingRequest,
    user: CurrentUser,
    session: DatabaseSession,
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> JSONResponse:
    try:
        clearing = await ensure_clearing_account(session)
        status, body, replayed = await post_movement(
            session,
            actor_id=user.id,
            request_key=request_key,
            source_id=clearing,
            destination_id=payload.account_id,
            amount=payload.amount,
            kind="FUNDING",
            merchant="개발용 가상 충전",
            category="개발용충전",
        )
        await session.commit()
    except IdempotencyConflict:
        await session.rollback()
        raise HTTPException(409, "Request key already used", headers=NO_STORE) from None
    except SQLAlchemyError, OSError, TimeoutError:
        await session.rollback()
        raise unavailable() from None
    return JSONResponse(
        body,
        status_code=status,
        headers={
            **NO_STORE,
            "Idempotency-Replayed": str(replayed).lower(),
        },
    )


@router.get("/development/funding-requests/{request_key}", dependencies=[Depends(development_only)])
async def funding_result(
    request_key: UUID, user: CurrentUser, session: DatabaseSession
) -> JSONResponse:
    try:
        result = await session.get(LedgerRequest, (user.id, request_key))
        if result is None:
            raise HTTPException(404, "Request result unavailable", headers=NO_STORE)
        return JSONResponse(
            {"status": result.response_status, "body": result.response_body}, headers=NO_STORE
        )
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None


async def history_response(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    query: HistoryQuery,
    account_id: UUID | None = None,
) -> dict[str, Any]:
    before = decode_history_cursor(query.cursor, account_id) if query.cursor else None
    try:
        if (
            account_id is not None
            and await find_owned_account(session, user.id, account_id) is None
        ):
            raise HTTPException(404, "Account not found", headers=NO_STORE)
        rows = await list_history(
            session, user.id, query.filters(), query.limit + 1, account_id, before
        )
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None
    items = [
        {
            "id": str(journal.id),
            "account_id": str(account.id),
            "account_number": account.account_number,
            "account_name": account.display_name,
            "kind": journal.kind,
            "merchant": journal.merchant,
            "category": journal.category,
            "occurred_at": journal.occurred_at.isoformat(),
            "amount": str(posting.signed_amount),
            "balance_after": str(posting.balance_after),
        }
        for journal, posting, account in rows[: query.limit]
    ]
    cursor = None
    if len(rows) > query.limit:
        journal, _, account = rows[query.limit - 1]
        cursor = encode_history_cursor(journal.occurred_at, journal.id, account.id)
    response.headers.update(NO_STORE)
    return {"items": items, "next_cursor": cursor}


@router.get("/accounts/{account_id}/transactions")
async def transactions(
    account_id: UUID,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    query: Annotated[HistoryQuery, Query()],
) -> dict[str, Any]:
    return await history_response(user, session, response, query, account_id)


@router.get("/transactions")
async def all_transactions(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    query: Annotated[HistoryQuery, Query()],
) -> dict[str, Any]:
    return await history_response(user, session, response, query)


@router.get("/my-data/analysis")
async def spending_analysis(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")] = None,
) -> dict[str, Any]:
    selected, _, end = month_bounds(month)
    start = (
        datetime.strptime(offset_month(selected, -5), "%Y-%m").replace(tzinfo=SEOUL).astimezone(UTC)
    )
    today = datetime.now(SEOUL).date()
    try:
        groups = await expense_groups(session, user.id, start, end, today)
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None
    report = analyze_spending(groups, selected, today=today)
    response.headers.update(NO_STORE)
    return asdict(report)


@router.get("/my-data")
async def my_data(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")] = None,
) -> dict[str, Any]:
    selected, start, end = month_bounds(month)
    try:
        # One aggregate query ensures category totals share a single DB snapshot.
        grouped = (
            await session.execute(
                select(
                    JournalEntry.kind,
                    JournalEntry.category,
                    func.sum(Posting.signed_amount),
                    func.count(),
                )
                .select_from(Posting)
                .join(Account)
                .join(JournalEntry)
                .where(
                    Account.owner_id == user.id,
                    Account.kind == "CUSTOMER",
                    JournalEntry.occurred_at >= start,
                    JournalEntry.occurred_at < end,
                )
                .group_by(JournalEntry.kind, JournalEntry.category)
            )
        ).all()
        balance = await session.scalar(
            select(func.coalesce(func.sum(Account.balance), 0)).where(
                Account.owner_id == user.id,
                Account.kind == "CUSTOMER",
            )
        )
        profile = await session.get(FinancialProfile, user.id)
        recent = (
            await session.execute(
                select(JournalEntry, Posting, Account)
                .select_from(Posting)
                .join(Account)
                .join(JournalEntry)
                .where(
                    Account.owner_id == user.id,
                    Account.kind == "CUSTOMER",
                    JournalEntry.occurred_at >= start,
                    JournalEntry.occurred_at < end,
                )
                .order_by(JournalEntry.occurred_at.desc(), JournalEntry.id.desc(), Account.id)
                .limit(20)
            )
        ).all()
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None
    categories: dict[str, int] = {}
    income, expense, funding, count = 0, 0, 0, 0
    for kind, category, total, number in grouped:
        if kind == "EXPENSE":
            categories[category] = categories.get(category, 0) - int(total)
            expense -= int(total)
            count += number
        elif kind == "INCOME":
            income += int(total)
        elif kind == "FUNDING":
            funding += int(total)
    response.headers.update(NO_STORE)
    return {
        "month": selected,
        "total_balance": str(balance),
        "income": str(income),
        "expense": str(expense),
        "net_income": str(income - expense),
        "development_funding": str(funding),
        "expense_count": count,
        "categories": [
            {"category": key, "amount": str(value)}
            for key, value in sorted(categories.items(), key=lambda item: (-item[1], item[0]))
        ],
        "profile": {
            "display_name": profile.display_name,
            "occupation": profile.occupation,
            "description": profile.description,
            "synthetic": profile.synthetic,
        }
        if profile
        else None,
        "recent": [
            {
                "id": str(journal.id),
                "account_number": account.account_number,
                "account_name": account.display_name,
                "kind": journal.kind,
                "merchant": journal.merchant,
                "category": journal.category,
                "amount": str(posting.signed_amount),
                "occurred_at": journal.occurred_at.isoformat(),
            }
            for journal, posting, account in recent
        ],
    }
