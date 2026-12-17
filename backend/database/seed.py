"""Explicit, repeatable development-only sample users and zero-balance accounts."""

import asyncio
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.config import DatabaseSettings
from backend.database.models import Account, User
from backend.database.session import Database

DEMO_ISSUER = "https://demo.invalid"


class SeedSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )
    environment: Literal["development", "test", "production"] = "development"


async def seed_demo_data(session: AsyncSession) -> None:
    """Insert synthetic records without changing existing roles or balances.

    The caller owns the transaction and must commit explicitly.
    """
    for index, subject in enumerate(("demo-user-001", "demo-user-002"), start=1):
        await session.execute(
            insert(User)
            .values(auth_issuer=DEMO_ISSUER, auth_subject=subject)
            .on_conflict_do_nothing(index_elements=["auth_issuer", "auth_subject"])
        )
        user_id = (
            await session.execute(
                select(User.id).where(User.auth_issuer == DEMO_ISSUER, User.auth_subject == subject)
            )
        ).scalar_one()
        account_id = uuid5(NAMESPACE_URL, f"{DEMO_ISSUER}/{subject}/account")
        await session.execute(
            insert(Account)
            .values(id=account_id, owner_id=user_id, display_name=f"샘플 통장 {index}")
            .on_conflict_do_nothing(index_elements=["id"])
        )
        owner_id = await session.scalar(select(Account.owner_id).where(Account.id == account_id))
        if owner_id != user_id:
            raise RuntimeError("Demo account identifier conflicts with an existing account")


async def main() -> None:
    if SeedSettings().environment != "development":
        raise RuntimeError("Sample data creation is allowed only in development")
    database = Database(DatabaseSettings())
    try:
        async with database.session() as session:
            await seed_demo_data(session)
            await session.commit()
    finally:
        await database.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except SQLAlchemyError, OSError, TimeoutError, RuntimeError:
        raise SystemExit(
            "Sample data creation failed. Check development mode, DB access and "
            "alembic upgrade head. Connection details have been omitted."
        ) from None
    print("Development sample data ready: 2 users and 2 accounts; existing balances unchanged.")
