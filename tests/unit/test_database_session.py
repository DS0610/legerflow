"""Session ownership and cleanup without a network dependency."""

from asyncio import CancelledError
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr

from backend.database.config import DatabaseSettings
from backend.database.session import Database


@pytest.mark.asyncio
async def test_sessions_are_independent_and_never_auto_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = Database(DatabaseSettings(password=SecretStr("synthetic-password")))
    try:
        async with database.session() as first, database.session() as second:
            assert first is not second
            commit = AsyncMock()
            close = AsyncMock(wraps=first.close)
            monkeypatch.setattr(first, "commit", commit)
            monkeypatch.setattr(first, "close", close)
        commit.assert_not_awaited()
        close.assert_awaited_once()
    finally:
        await database.dispose()


@pytest.mark.parametrize("error", [RuntimeError("synthetic-error"), CancelledError()])
@pytest.mark.asyncio
async def test_errors_and_cancellation_roll_back_and_close(
    monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    database = Database(DatabaseSettings(password=SecretStr("synthetic-password")))
    try:
        with pytest.raises(type(error)):
            async with database.session() as session:
                rollback = AsyncMock(wraps=session.rollback)
                close = AsyncMock(wraps=session.close)
                monkeypatch.setattr(session, "rollback", rollback)
                monkeypatch.setattr(session, "close", close)
                raise error
        rollback.assert_awaited_once()
        close.assert_awaited_once()
    finally:
        await database.dispose()
