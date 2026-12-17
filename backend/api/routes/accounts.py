"""Authenticated KRW account opening and owner-only reads."""

import base64
import binascii
import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from sqlalchemy.exc import SQLAlchemyError

from backend.api.auth.dependencies import NO_STORE, CurrentUser
from backend.api.dependencies import DatabaseSession
from backend.database.repositories.accounts import (
    IdempotencyConflict,
    find_owned_account,
    list_owned_accounts,
    open_account,
    rename_owned_account,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])


class OpenAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Literal["KRW"] = "KRW"


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    account_number: str
    display_name: str | None = None
    currency: str
    status: str
    balance: Decimal
    created_at: datetime


class RenameAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=60)
    ]

    @field_validator("display_name")
    @classmethod
    def printable_name(cls, value: str) -> str:
        if not value.isprintable():
            raise ValueError("Account name must contain printable characters only")
        return value


class AccountListResponse(BaseModel):
    items: list[AccountResponse]
    next_cursor: str | None


def encode_cursor(created_at: datetime, account_id: UUID) -> str:
    return (
        base64.urlsafe_b64encode(json.dumps([created_at.isoformat(), str(account_id)]).encode())
        .decode()
        .rstrip("=")
    )


def decode_cursor(value: str) -> tuple[datetime, UUID]:
    try:
        values = json.loads(
            base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        )
        if not isinstance(values, list) or len(values) != 2:
            raise ValueError
        timestamp, account_id = datetime.fromisoformat(values[0]), UUID(values[1])
        if timestamp.utcoffset() is None:
            raise ValueError
        return timestamp, account_id
    except ValueError, TypeError, AttributeError, binascii.Error, OverflowError:
        raise HTTPException(422, "Invalid account cursor", headers=NO_STORE) from None


def unavailable() -> HTTPException:
    return HTTPException(503, "Account service temporarily unavailable", headers=NO_STORE)


@router.post("", response_model=AccountResponse, status_code=201)
async def create_account(
    payload: OpenAccountRequest,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> AccountResponse:
    digest = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
    try:
        body, replayed = await open_account(session, user.id, request_key, digest)
        result = AccountResponse.model_validate(body)
        await session.commit()
    except IdempotencyConflict:
        await session.rollback()
        raise HTTPException(409, "Request key already used", headers=NO_STORE) from None
    except SQLAlchemyError, OSError, TimeoutError:
        await session.rollback()
        raise unavailable() from None
    response.headers.update(NO_STORE)
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return result


@router.get("", response_model=AccountListResponse)
async def get_accounts(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
) -> AccountListResponse:
    before = decode_cursor(cursor) if cursor else None
    try:
        rows = await list_owned_accounts(session, user.id, limit + 1, before)
        items = [AccountResponse.model_validate(row) for row in rows[:limit]]
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None
    response.headers.update(NO_STORE)
    next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if len(rows) > limit else None
    return AccountListResponse(items=items, next_cursor=next_cursor)


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: UUID,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
) -> AccountResponse:
    try:
        row = await find_owned_account(session, user.id, account_id)
        if row is None:
            raise HTTPException(404, "Account not found", headers=NO_STORE)
        result = AccountResponse.model_validate(row)
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None
    response.headers.update(NO_STORE)
    return result


@router.patch("/{account_id}", response_model=AccountResponse)
async def rename_account(
    account_id: UUID,
    payload: RenameAccountRequest,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
) -> AccountResponse:
    try:
        row = await rename_owned_account(session, user.id, account_id, payload.display_name)
        if row is None:
            raise HTTPException(404, "Account not found", headers=NO_STORE)
        result = AccountResponse.model_validate(row)
        await session.commit()
    except SQLAlchemyError, OSError, TimeoutError:
        await session.rollback()
        raise unavailable() from None
    response.headers.update(NO_STORE)
    return result
