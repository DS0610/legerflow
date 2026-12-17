"""Session cookies must be HttpOnly and session-scoped, with Secure enabled in production."""

import pytest
from fastapi import FastAPI, Request, Response

from backend.api.auth.browser_session import set_session_cookie
from backend.api.core.config import Settings


@pytest.mark.parametrize("environment, secure", [("development", False), ("production", True)])
def test_session_cookie_attributes(environment: str, secure: bool) -> None:
    application = FastAPI()
    application.state.settings = Settings(environment=environment)
    request = Request({"type": "http", "app": application})
    response = Response()
    set_session_cookie(response, request, "synthetic-session-token")
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert "Path=/api/v1/auth" in cookie
    assert "Max-Age" not in cookie and "expires=" not in cookie.lower()
    assert ("; Secure" in cookie) == secure
