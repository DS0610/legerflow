"""Email/password registration and login."""

import re
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.exc import SQLAlchemyError

from backend.api.auth.browser_session import (
    clear_session_cookie,
    read_session_cookie,
    require_browser_request,
    set_session_cookie,
)
from backend.api.auth.dependencies import NO_STORE, LocalAuth, unauthorized
from backend.api.auth.service import new_refresh_token, refresh_token_hash
from backend.api.dependencies import DatabaseSession
from backend.api.routes.users import UserResponse
from backend.database.models import LoginSession, User
from backend.database.repositories.sessions import (
    create_session,
    revoke_session,
    use_refresh_session,
)
from backend.database.repositories.users import create_local_user, find_user_by_email

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        local, separator, domain = email.partition("@")
        labels = domain.split(".")
        if (
            not separator
            or not email.isascii()
            or len(local) > 64
            or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)
            or local.startswith(".")
            or local.endswith(".")
            or ".." in local
            or len(labels) < 2
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels
            )
        ):
            raise ValueError("Enter a valid ASCII email address")
        return email


class RegisterRequest(LoginRequest):
    password: SecretStr = Field(min_length=6, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    idle_timeout_seconds: int
    idle_expires_at: datetime
    session_expires_at: datetime


def session_tokens(auth: LocalAuth, record: LoginSession, user: User) -> TokenResponse:
    return TokenResponse(
        access_token=auth.issue_token(user.id, record.id),
        expires_in=auth.settings.access_token_minutes * 60,
        idle_timeout_seconds=auth.settings.idle_timeout_seconds,
        idle_expires_at=min(
            record.last_seen_at + timedelta(seconds=auth.settings.idle_timeout_seconds),
            record.expires_at,
        ),
        session_expires_at=record.expires_at,
    )


@router.post("/register", status_code=201, response_model=UserResponse)
async def register(
    data: RegisterRequest,
    response: Response,
    auth: LocalAuth,
    session: DatabaseSession,
) -> UserResponse:
    password_hash = await auth.hash_password(data.password.get_secret_value())
    try:
        user = await create_local_user(session, data.email, password_hash)
        if user is None:
            raise HTTPException(
                status_code=409, detail="Email is already registered", headers=NO_STORE
            )
        await session.commit()
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            status_code=503, detail="Registration temporarily unavailable", headers=NO_STORE
        ) from None
    response.headers.update(NO_STORE)
    return UserResponse.model_validate(user)


@router.post(
    "/login", response_model=TokenResponse, dependencies=[Depends(require_browser_request)]
)
async def login(
    data: LoginRequest,
    response: Response,
    auth: LocalAuth,
    session: DatabaseSession,
    request: Request,
) -> TokenResponse:
    try:
        user = await find_user_by_email(session, data.email)
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            status_code=503, detail="Login temporarily unavailable", headers=NO_STORE
        ) from None
    valid = await auth.verify_password(
        data.password.get_secret_value(),
        user.password_hash if user is not None else None,
    )
    if not valid or user is None or user.status != "ACTIVE":
        raise unauthorized()
    now = datetime.now(UTC)
    raw_token = new_refresh_token()
    try:
        old_cookie = read_session_cookie(request)
        if old_cookie is not None:
            await revoke_session(session, refresh_token_hash(old_cookie), now)
        record = await create_session(
            session,
            user.id,
            refresh_token_hash(raw_token),
            now,
            now + timedelta(seconds=auth.settings.session_max_seconds),
        )
        await session.commit()
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            status_code=503, detail="Login temporarily unavailable", headers=NO_STORE
        ) from None
    response.headers.update(NO_STORE)
    set_session_cookie(response, request, raw_token)
    return session_tokens(auth, record, user)


@router.post(
    "/refresh", response_model=TokenResponse, dependencies=[Depends(require_browser_request)]
)
async def refresh_session(
    request: Request,
    response: Response,
    auth: LocalAuth,
    session: DatabaseSession,
) -> TokenResponse | JSONResponse:
    raw_token = read_session_cookie(request)
    result = None
    try:
        if raw_token is not None:
            result = await use_refresh_session(
                session,
                refresh_token_hash(raw_token),
                datetime.now(UTC),
                auth.settings.idle_timeout_seconds,
            )
            await session.commit()
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            status_code=503, detail="Session service temporarily unavailable", headers=NO_STORE
        ) from None
    if result is None:
        failure = JSONResponse(
            status_code=401, content={"detail": "Invalid credentials"}, headers=NO_STORE
        )
        # A delayed invalid refresh must not erase a newer login's cookie in another tab.
        # The server rejects this token; explicit logout clears the browser cookie.
        return failure
    record, user = result
    response.headers.update(NO_STORE)
    return session_tokens(auth, record, user)


@router.post("/logout", status_code=204, dependencies=[Depends(require_browser_request)])
async def logout(request: Request, session: DatabaseSession) -> Response:
    raw_token = read_session_cookie(request)
    try:
        if raw_token is not None:
            await revoke_session(session, refresh_token_hash(raw_token), datetime.now(UTC))
            await session.commit()
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            status_code=503, detail="Logout temporarily unavailable", headers=NO_STORE
        ) from None
    response = Response(status_code=204, headers=NO_STORE)
    clear_session_cookie(response, request)
    return response
