"""Host-only HttpOnly session cookies and same-origin write checks."""

from typing import Annotated, cast

from fastapi import Header, HTTPException, Request, Response

from backend.api.auth.config import JWTSettings

COOKIE_NAME = "flow_session"
COOKIE_PATH = "/api/v1/auth"


def require_browser_request(
    request: Request,
    marker: Annotated[str | None, Header(alias="X-Flow-Request")] = None,
) -> None:
    settings = cast(JWTSettings, request.app.state.jwt_settings)
    origin = request.headers.get("origin")
    own_origin = str(request.base_url).rstrip("/")
    if (
        marker != "1"
        or request.headers.get("sec-fetch-site") == "cross-site"
        or (origin is not None and origin not in [own_origin, *settings.allowed_origins])
    ):
        raise HTTPException(
            status_code=403,
            detail="Request origin could not be verified",
            headers={"Cache-Control": "no-store"},
        )


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.environment == "production",
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.environment == "production",
    )


def read_session_cookie(request: Request) -> str | None:
    value = request.cookies.get(COOKIE_NAME)
    return value if value and len(value) <= 256 and value.isascii() else None
