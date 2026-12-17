"""Session validity is checked against server time on every protected request."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import LoginSession, User


async def create_session(
    session: AsyncSession,
    user_id: UUID,
    token_hash: str,
    now: datetime,
    expires_at: datetime,
) -> LoginSession:
    record = LoginSession(
        user_id=user_id,
        token_hash=token_hash,
        created_at=now,
        last_seen_at=now,
        expires_at=expires_at,
    )
    session.add(record)
    await session.flush()
    return record


async def use_refresh_session(
    session: AsyncSession,
    token_hash: str,
    now: datetime,
    idle_seconds: int,
) -> tuple[LoginSession, User] | None:
    record = await session.scalar(
        select(LoginSession).where(LoginSession.token_hash == token_hash).with_for_update()
    )
    if (
        record is None
        or record.revoked_at is not None
        or record.expires_at <= now
        or record.last_seen_at <= now - timedelta(seconds=idle_seconds)
    ):
        return None
    user = await session.get(User, record.user_id)
    if user is None or user.status != "ACTIVE":
        record.revoked_at = now
        return None
    record.last_seen_at = now
    await session.flush()
    return record, user


async def use_access_session(
    session: AsyncSession,
    session_id: UUID,
    user_id: UUID,
    now: datetime,
    idle_seconds: int,
) -> User | None:
    owner = await session.scalar(
        update(LoginSession)
        .where(
            LoginSession.id == session_id,
            LoginSession.user_id == user_id,
            LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > now,
            LoginSession.last_seen_at > now - timedelta(seconds=idle_seconds),
        )
        .values(last_seen_at=now)
        .returning(LoginSession.user_id)
    )
    return await session.get(User, owner) if owner is not None else None


async def revoke_session(session: AsyncSession, token_hash: str, now: datetime) -> None:
    await session.execute(
        update(LoginSession)
        .where(
            LoginSession.token_hash == token_hash,
            LoginSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
