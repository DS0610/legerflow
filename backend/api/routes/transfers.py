"""Own-account transfers with durable results, available in every application environment."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictStr, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from backend.api.auth.dependencies import NO_STORE, CurrentUser
from backend.api.dependencies import DatabaseSession
from backend.api.routes.accounts import unavailable
from backend.database.models import LedgerRequest
from backend.database.repositories.accounts import IdempotencyConflict
from backend.database.repositories.ledger import parse_amount, post_movement

router = APIRouter(prefix="/transfers", tags=["transfers"])


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    destination_account_number: Annotated[
        str, StringConstraints(strict=True, pattern=r"^[0-9]{12}$")
    ]
    amount: StrictStr

    @field_validator("amount")
    @classmethod
    def valid_amount(cls, value: str) -> str:
        parse_amount(value)
        return value


@router.post("")
async def transfer(
    payload: TransferRequest,
    user: CurrentUser,
    session: DatabaseSession,
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> JSONResponse:
    try:
        status, body, replayed = await post_movement(
            session,
            actor_id=user.id,
            request_key=request_key,
            source_id=payload.source_id,
            destination_id=UUID(int=0),
            destination_account_number=payload.destination_account_number,
            amount=payload.amount,
            kind="TRANSFER",
            merchant="내 통장끼리 송금",
            category="통장 이동",
        )
        await session.commit()
    except IdempotencyConflict:
        await session.rollback()
        raise HTTPException(409, {"code": "IDEMPOTENCY_CONFLICT"}, headers=NO_STORE) from None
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


@router.get("/requests/{request_key}")
async def transfer_result(
    request_key: UUID,
    user: CurrentUser,
    session: DatabaseSession,
) -> JSONResponse:
    try:
        row = await session.scalar(
            select(LedgerRequest).where(
                LedgerRequest.actor_id == user.id,
                LedgerRequest.request_key == request_key,
                LedgerRequest.response_body["operation"].astext == "TRANSFER",
            )
        )
        if row is None:
            raise HTTPException(404, "Request result unavailable", headers=NO_STORE)
        return JSONResponse(
            {"status": row.response_status, "body": row.response_body}, headers=NO_STORE
        )
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None
