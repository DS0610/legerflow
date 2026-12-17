"""Bearer authentication using locally issued access tokens."""

from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError

from backend.api.auth.service import AccessIdentity, AuthService, InvalidAccessToken
from backend.api.dependencies import DatabaseSession
from backend.database.models import User
from backend.database.repositories.sessions import use_access_session

bearer = HTTPBearer(auto_error=False)
NO_STORE = {"Cache-Control": "no-store"}


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Invalid credentials",
        headers={**NO_STORE, "WWW-Authenticate": "Bearer"},
    )


def get_auth_service(request: Request) -> AuthService:
    service = cast(AuthService | None, request.app.state.auth_service)
    if service is None:
        raise HTTPException(
            status_code=503, detail="JWT signing key is not configured", headers=NO_STORE
        )
    return service


async def get_identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AccessIdentity:
    if credentials is None:
        raise unauthorized()
    try:
        return get_auth_service(request).verify_token(credentials.credentials)
    except InvalidAccessToken:
        raise unauthorized() from None


async def get_current_user(
    identity: Annotated[AccessIdentity, Depends(get_identity)],
    session: DatabaseSession,
    auth: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    try:
        user = await use_access_session(
            session,
            identity.session_id,
            identity.user_id,
            datetime.now(UTC),
            auth.settings.idle_timeout_seconds,
        )
        if user is not None and user.status == "ACTIVE":
            await session.commit()
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            status_code=503, detail="User service temporarily unavailable", headers=NO_STORE
        ) from None
    if user is None:
        raise unauthorized()
    if user.status != "ACTIVE":
        raise HTTPException(status_code=403, detail="User is inactive", headers=NO_STORE)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
LocalAuth = Annotated[AuthService, Depends(get_auth_service)]
