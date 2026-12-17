"""Validated transaction queries and stable cursors for journal/account pairs."""

import base64
import binascii
import json
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.database.repositories.history import HistoryFilter

MoneyBound = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,19})$", max_length=20)]


class HistoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date_from: date | None = None
    date_to: date | None = None
    direction: Literal["all", "in", "out"] = "all"
    min_amount: MoneyBound | None = None
    max_amount: MoneyBound | None = None
    q: Annotated[str, Field(max_length=100)] = ""
    limit: Annotated[int, Field(ge=1, le=100)] = 20
    cursor: Annotated[str | None, Field(max_length=512)] = None

    @field_validator("q")
    @classmethod
    def clean_search(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def valid_ranges(self) -> HistoryQuery:
        if any(
            value is not None and not 1970 <= value.year <= 9998
            for value in (self.date_from, self.date_to)
        ):
            raise ValueError("Date is out of range")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("Start date must not be after end date")
        if (
            self.min_amount is not None
            and self.max_amount is not None
            and int(self.min_amount) > int(self.max_amount)
        ):
            raise ValueError("Minimum amount must not exceed maximum amount")
        return self

    def filters(self) -> HistoryFilter:
        zone = ZoneInfo("Asia/Seoul")
        return HistoryFilter(
            start=datetime.combine(self.date_from, time.min, zone).astimezone(UTC)
            if self.date_from
            else None,
            end=datetime.combine(self.date_to + timedelta(days=1), time.min, zone).astimezone(UTC)
            if self.date_to
            else None,
            direction=self.direction,
            minimum=Decimal(self.min_amount) if self.min_amount is not None else None,
            maximum=Decimal(self.max_amount) if self.max_amount is not None else None,
            merchant=self.q,
        )


def encode_history_cursor(timestamp: datetime, journal_id: UUID, account_id: UUID) -> str:
    return (
        base64.urlsafe_b64encode(
            json.dumps([timestamp.isoformat(), str(journal_id), str(account_id)]).encode()
        )
        .decode()
        .rstrip("=")
    )


def decode_history_cursor(
    value: str, account_id: UUID | None = None
) -> tuple[datetime, UUID, UUID]:
    try:
        values = json.loads(
            base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        )
        if not isinstance(values, list):
            raise ValueError
        if len(values) == 2 and account_id is not None:
            values.append(str(account_id))
        if len(values) != 3:
            raise ValueError
        timestamp, journal, account = (
            datetime.fromisoformat(values[0]),
            UUID(values[1]),
            UUID(values[2]),
        )
        if timestamp.utcoffset() is None or (account_id is not None and account != account_id):
            raise ValueError
        return timestamp, journal, account
    except ValueError, TypeError, AttributeError, binascii.Error, OverflowError:
        raise HTTPException(
            422, "Invalid transaction cursor", headers={"Cache-Control": "no-store"}
        ) from None
