"""Opt-in migration and model tests in an isolated, rolled-back PostgreSQL schema."""

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.database.config import DatabaseSettings
from backend.database.models import Account, Base, User
from backend.database.repositories.sessions import (
    create_session,
    revoke_session,
    use_access_session,
    use_refresh_session,
)
from backend.database.repositories.users import create_local_user, find_user_by_email
from backend.database.seed import DEMO_ISSUER, seed_demo_data
from backend.database.session import Database

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.environ.get("RUN_POSTGRES_TESTS") != "1",
        reason="Set RUN_POSTGRES_TESTS=1 to run isolated PostgreSQL schema tests",
    ),
]


@pytest_asyncio.fixture
async def migrated_database() -> AsyncIterator[Database]:
    root = Path(__file__).resolve().parents[2]
    database = Database(DatabaseSettings(_env_file=root / ".env"))
    try:
        async with database.engine.connect() as connection:
            transaction = await connection.begin()
            try:
                schema = f"test_models_{uuid4().hex}"
                await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
                await connection.execute(
                    text("SELECT set_config('search_path', :schema, true)"), {"schema": schema}
                )

                def upgrade(sync_connection: Connection) -> None:
                    config = Config(str(root / "alembic.ini"))
                    config.attributes["connection"] = sync_connection
                    command.upgrade(config, "head")

                await connection.run_sync(upgrade)
                database.session_factory = async_sessionmaker(
                    connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
                )
                yield database
            finally:
                # Schema, version tracking and synthetic rows all disappear together.
                await transaction.rollback()
    finally:
        await database.dispose()


async def test_migration_matches_models_and_supports_downgrade(
    migrated_database: Database,
) -> None:
    root = Path(__file__).resolve().parents[2]
    async with migrated_database.session() as session:
        connection = await session.connection()

        def check_schema(sync_connection: Connection) -> None:
            config = Config(str(root / "alembic.ini"))
            config.attributes["connection"] = sync_connection
            context = MigrationContext.configure(sync_connection)
            assert context.get_current_revision() == "0008"
            assert compare_metadata(context, Base.metadata) == []
            command.downgrade(config, "base")
            assert inspect(sync_connection).get_table_names() == ["alembic_version"]
            command.upgrade(config, "head")
            assert compare_metadata(context, Base.metadata) == []

        await connection.run_sync(check_schema)


async def test_sample_data_is_repeatable_and_accounts_start_at_zero(
    migrated_database: Database,
) -> None:
    for _ in range(2):
        async with migrated_database.session() as session:
            await seed_demo_data(session)
            await session.commit()

    async with migrated_database.session() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 2
        accounts = (await session.scalars(select(Account))).all()
        assert len(accounts) == 2
        assert all(account.balance == Decimal("0") for account in accounts)
        assert all(account.currency == "KRW" and account.kind == "CUSTOMER" for account in accounts)
        assert all(account.created_at.tzinfo is not None for account in accounts)
        assert len({account.account_number for account in accounts}) == 2
        assert all(
            len(account.account_number) == 12
            and account.account_number.isascii()
            and account.account_number.isdigit()
            for account in accounts
        )


async def test_account_number_migration_preserves_existing_accounts_and_opening_results(
    migrated_database: Database,
) -> None:
    root = Path(__file__).resolve().parents[2]
    async with migrated_database.session() as session:
        connection = await session.connection()

        def migrate(sync_connection: Connection, revision: str) -> None:
            config = Config(str(root / "alembic.ini"))
            config.attributes["connection"] = sync_connection
            if revision == "0004":
                command.downgrade(config, revision)
            else:
                command.upgrade(config, revision)

        await connection.run_sync(migrate, "0004")
        user = await create_local_user(session, "legacy@example.invalid", "synthetic-hash")
        assert user is not None
        account_id, other_id, key = uuid4(), uuid4(), uuid4()
        for row_id, balance in [(account_id, 123), (other_id, 456)]:
            await connection.execute(
                text("INSERT INTO accounts (id, owner_id, balance) VALUES (:id, :owner, :balance)"),
                {"id": row_id, "owner": user.id, "balance": balance},
            )
        await connection.execute(
            text(
                "INSERT INTO account_openings "
                "(user_id, request_key, request_hash, account_id, response_body) "
                "VALUES (:owner, :key, :hash, :id, "
                "jsonb_build_object('id', CAST(:id AS text), 'balance', '0'))"
            ),
            {"owner": user.id, "key": key, "hash": "a" * 64, "id": account_id},
        )
        await connection.run_sync(migrate, "head")
        rows = (
            await session.scalars(
                select(Account).where(Account.kind == "CUSTOMER").order_by(Account.balance)
            )
        ).all()
        assert [row.id for row in rows] == [account_id, other_id]
        assert all(row.display_name == f"나의 통장 · {row.account_number[-4:]}" for row in rows)
        assert [row.balance for row in rows] == [Decimal(123), Decimal(456)]
        assert len({row.account_number for row in rows}) == 2
        from backend.database.repositories.accounts import open_account

        body, replayed = await open_account(session, user.id, key, "a" * 64)
        assert replayed and body["account_number"] == rows[0].account_number
        assert body["balance"] == "0"
        assert (
            await session.scalar(
                select(func.count()).select_from(Account).where(Account.kind == "CUSTOMER")
            )
            == 2
        )


async def test_database_rejects_invalid_identity_and_account_data(
    migrated_database: Database,
) -> None:
    async with migrated_database.session() as session:
        user = User(auth_issuer=DEMO_ISSUER, auth_subject="constraint-test")
        session.add(user)
        await session.flush()
        owner_id = user.id
        await session.commit()

    invalid_rows = [
        User(auth_issuer=DEMO_ISSUER, auth_subject="constraint-test"),
        User(auth_issuer=DEMO_ISSUER, auth_subject="bad-role", role="ADMIN"),
        Account(owner_id=uuid4()),
        Account(owner_id=owner_id, currency="USD"),
        Account(owner_id=None),
        Account(owner_id=owner_id, balance=Decimal("-1")),
        Account(owner_id=owner_id, balance=Decimal("NaN")),
        Account(owner_id=owner_id, kind="SYSTEM"),
        Account(owner_id=owner_id, account_number="abcdefghijkl"),
        Account(owner_id=owner_id, account_number="123"),
    ]
    for row in invalid_rows:
        with pytest.raises(IntegrityError):
            async with migrated_database.session() as session:
                session.add(row)
                await session.flush()


async def test_local_registration_has_unique_email_and_safe_defaults(
    migrated_database: Database,
) -> None:
    async with migrated_database.session() as session:
        user = await create_local_user(session, "local@example.invalid", "synthetic-hash")
        assert user is not None and user.role == "CUSTOMER" and user.status == "ACTIVE"
        user_id = user.id
        await session.commit()
    async with migrated_database.session() as session:
        same_user = await find_user_by_email(session, "local@example.invalid")
        assert same_user is not None and same_user.id == user_id
        assert await create_local_user(session, "local@example.invalid", "different-hash") is None


async def test_register_login_and_me_with_real_postgres(migrated_database: Database) -> None:
    import httpx
    from asgi_lifespan import LifespanManager
    from pydantic import SecretStr

    from backend.api.auth.config import JWTSettings
    from backend.api.core.config import Settings
    from backend.api.dependencies import get_session
    from backend.api.main import create_app

    application = create_app(
        Settings(environment="test"),
        DatabaseSettings(password=SecretStr("synthetic-only")),
        JWTSettings(secret_key=SecretStr("synthetic-test-only-signing-key-".ljust(64, "x"))),
    )

    async def provide_session():
        async with migrated_database.session() as session:
            yield session

    application.dependency_overrides[get_session] = provide_session
    data = {"email": "local-api@example.invalid", "password": "synthetic-password-12345"}
    async with (
        LifespanManager(application),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application),
            base_url="http://test",
            headers={"X-Flow-Request": "1"},
        ) as client,
    ):
        registration = await client.post("/api/v1/auth/register", json=data)
        assert registration.status_code == 201
        assert "password" not in registration.text
        assert (await client.post("/api/v1/auth/register", json=data)).status_code == 409
        login = await client.post("/api/v1/auth/login", json=data)
        assert login.status_code == 200
        response = await client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )
        assert response.status_code == 200
        assert response.json()["id"] == registration.json()["id"]


async def test_session_deadlines_and_revocation_in_postgres(migrated_database: Database) -> None:
    now = datetime.now(UTC)
    async with migrated_database.session() as session:
        user = await create_local_user(session, "session@example.invalid", "synthetic-hash")
        assert user is not None
        record = await create_session(session, user.id, "a" * 64, now, now + timedelta(hours=2))
        await session.commit()
        session_id, user_id = record.id, user.id
    async with migrated_database.session() as session:
        assert await use_access_session(session, session_id, user_id, now, 300) is not None
        await session.commit()
    async with migrated_database.session() as session:
        assert (
            await use_refresh_session(session, "a" * 64, now + timedelta(seconds=300), 300) is None
        )
        assert (
            await use_access_session(
                session, session_id, user_id, now + timedelta(seconds=300), 300
            )
            is None
        )
    async with migrated_database.session() as session:
        await revoke_session(session, "a" * 64, now)
        await session.commit()
    async with migrated_database.session() as session:
        assert await use_refresh_session(session, "a" * 64, now, 300) is None
        assert await use_access_session(session, session_id, user_id, now, 300) is None
