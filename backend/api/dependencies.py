"""Connect HTTP request dependencies to the application's database lifecycle."""

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.session import Database


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


async def get_session(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[AsyncSession]:
    """Provide a separate session per request; services own commit boundaries."""
    async with database.session() as session:
        yield session


DatabaseSession = Annotated[AsyncSession, Depends(get_session)]
