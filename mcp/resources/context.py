"""Authenticated context passed to read-only resources by the server."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import User


@dataclass(frozen=True)
class ToolContext:
    session: AsyncSession
    user: User
    today: date
    question: str = ""
    account_id: UUID | None = None
    previous_account_id: str | None = None
