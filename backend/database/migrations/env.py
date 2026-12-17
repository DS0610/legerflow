"""Run migrations using the same PostgreSQL settings as the API."""

import asyncio
from logging.config import fileConfig

from alembic import context
from alembic.util import CommandError
from sqlalchemy import Connection, pool
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

from backend.database.config import DatabaseSettings
from backend.database.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Render PostgreSQL SQL without reading credentials or opening a connection."""
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    # Use the URL object directly: no secrets or %-escaping in ConfigParser.
    engine = create_async_engine(
        DatabaseSettings().sqlalchemy_url,
        poolclass=pool.NullPool,
        echo=False,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    # A supplied synchronous connection supports programmatic migration tests.
    connection = config.attributes.get("connection")
    if isinstance(connection, Connection):
        do_run_migrations(connection)
        return
    try:
        asyncio.run(run_async_migrations())
    except OperationalError, OSError, TimeoutError:
        raise CommandError(
            "PostgreSQL connection failed. Check DB availability, POSTGRES_* settings "
            "and network access. Connection details have been omitted."
        ) from None


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
