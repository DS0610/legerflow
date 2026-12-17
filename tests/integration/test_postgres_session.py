"""Opt-in PostgreSQL transaction tests using connection-local temporary data."""

import os
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.database.config import DatabaseSettings
from backend.database.session import Database

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.environ.get("RUN_POSTGRES_TESTS") != "1",
        reason="Set RUN_POSTGRES_TESTS=1 to test against the configured PostgreSQL database",
    ),
]


async def test_postgres_explicit_commit_and_rollback() -> None:
    dotenv = Path(__file__).resolve().parents[2] / ".env"
    database = Database(DatabaseSettings(_env_file=dotenv))
    try:
        await database.check_connection()
        # One connection keeps the temporary table private to this test.
        async with database.engine.connect() as connection:
            await connection.execute(text("CREATE TEMP TABLE session_probe (value INTEGER)"))
            await connection.commit()
            database.session_factory = async_sessionmaker(connection, expire_on_commit=False)

            # Normal exit without commit must discard pending work.
            async with database.session() as session:
                await session.execute(text("INSERT INTO session_probe VALUES (1)"))

            async with database.session() as session:
                assert (
                    await session.execute(text("SELECT COUNT(*) FROM session_probe"))
                ).scalar() == 0
                await session.execute(text("INSERT INTO session_probe VALUES (2)"))
                await session.commit()

            with pytest.raises(RuntimeError, match="force rollback"):
                async with database.session() as session:
                    await session.execute(text("INSERT INTO session_probe VALUES (3)"))
                    raise RuntimeError("force rollback")

            async with database.session() as session:
                assert (
                    await session.execute(text("SELECT value FROM session_probe"))
                ).scalars().all() == [2]
    finally:
        await database.dispose()
