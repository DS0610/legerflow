"""Async PostgreSQL engine and explicit transaction ownership."""

from asyncio import timeout
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.database.config import DatabaseSettings


class Database:
    """Own one connection pool per application lifespan, not one per request."""

    def __init__(self, settings: DatabaseSettings) -> None:
        self.engine = create_async_engine(
            settings.sqlalchemy_url,
            echo=False,
            hide_parameters=True,
            pool_pre_ping=True,
            pool_timeout=5,
            connect_args={"connect_timeout": 5},
        )
        self.session_factory = async_sessionmaker(
            self.engine, expire_on_commit=False, autoflush=False
        )

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Close every session; roll back errors and never commit automatically.

        Uncommitted work is also discarded on normal close. Application services
        must explicitly commit their complete business transaction.
        """
        async with self.session_factory() as session:
            try:
                yield session
            except BaseException:
                # Include cancellation so interrupted requests do not keep work pending.
                await session.rollback()
                raise

    async def check_connection(self) -> None:
        """Bound pool checkout, connection and query time for readiness probes."""
        async with timeout(3), self.session() as session:
            await session.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        """Release pooled connections before the application event loop stops."""
        await self.engine.dispose()
