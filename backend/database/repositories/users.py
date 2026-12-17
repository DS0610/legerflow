"""Local users; persistence operations do not commit their caller's transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import User


async def find_user_by_id(session: AsyncSession, user_id: UUID) -> User | None:
    return await session.get(User, user_id)


async def find_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email))


async def create_local_user(
    session: AsyncSession,
    email: str,
    password_hash: str,
) -> User | None:
    return (
        await session.scalars(
            insert(User)
            .values(email=email, password_hash=password_hash)
            .on_conflict_do_nothing(index_elements=["email"])
            .returning(User)
        )
    ).one_or_none()
