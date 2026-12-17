"""Real password/JWT flow with a mocked persistence boundary; no real credentials."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth.config import JWTSettings
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.database.config import DatabaseSettings
from backend.database.models import LoginSession, User

PASSWORD = "synthetic-password-12345"
pytestmark = pytest.mark.asyncio


@pytest.fixture
def records() -> dict[str, User]:
    return {}


@pytest.fixture
def browser_sessions() -> dict[str, LoginSession]:
    return {}


@pytest_asyncio.fixture
async def client(
    jwt_settings: JWTSettings,
    monkeypatch: pytest.MonkeyPatch,
    records: dict[str, User],
    browser_sessions: dict[str, LoginSession],
) -> AsyncIterator[httpx.AsyncClient]:
    from backend.api.main import create_app

    application = create_app(
        Settings(environment="test"),
        DatabaseSettings(password=SecretStr("synthetic")),
        jwt_settings,
    )
    session = AsyncMock(spec=AsyncSession)

    async def provide_session() -> AsyncIterator[AsyncSession]:
        yield session

    async def create(db: AsyncSession, email: str, password_hash: str) -> User | None:
        if email in records:
            return None
        user = User(
            id=uuid4(),
            email=email,
            password_hash=password_hash,
            role="CUSTOMER",
            status="ACTIVE",
            created_at=datetime.now(UTC),
        )
        records[email] = user
        return user

    async def by_email(db: AsyncSession, email: str) -> User | None:
        return records.get(email)

    async def by_id(db: AsyncSession, user_id: UUID) -> User | None:
        return next((user for user in records.values() if user.id == user_id), None)

    async def create_browser_session(db, user_id, token_hash, now, expires_at):
        record = LoginSession(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            created_at=now,
            last_seen_at=now,
            expires_at=expires_at,
            revoked_at=None,
        )
        browser_sessions[token_hash] = record
        return record

    def usable(record, now, idle_seconds):
        return (
            record
            and record.revoked_at is None
            and record.expires_at > now
            and record.last_seen_at > now - timedelta(seconds=idle_seconds)
        )

    async def access(db, session_id, user_id, now, idle_seconds):
        record = next(
            (
                record
                for record in browser_sessions.values()
                if record.id == session_id and record.user_id == user_id
            ),
            None,
        )
        if not usable(record, now, idle_seconds):
            return None
        record.last_seen_at = now
        return await by_id(db, user_id)

    async def refresh(db, token_hash, now, idle_seconds):
        record = browser_sessions.get(token_hash)
        if not usable(record, now, idle_seconds):
            return None
        user = await by_id(db, record.user_id)
        if user is None or user.status != "ACTIVE":
            return None
        record.last_seen_at = now
        return record, user

    async def revoke(db, token_hash, now):
        record = browser_sessions.get(token_hash)
        if record:
            record.revoked_at = now

    monkeypatch.setattr("backend.api.routes.auth.create_local_user", create)
    monkeypatch.setattr("backend.api.routes.auth.find_user_by_email", by_email)
    monkeypatch.setattr("backend.api.auth.dependencies.use_access_session", access)
    monkeypatch.setattr("backend.api.routes.auth.create_session", create_browser_session)
    monkeypatch.setattr("backend.api.routes.auth.use_refresh_session", refresh)
    monkeypatch.setattr("backend.api.routes.auth.revoke_session", revoke)
    application.dependency_overrides[get_session] = provide_session
    async with (
        LifespanManager(application),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application),
            base_url="http://test",
            headers={"X-Flow-Request": "1"},
        ) as http,
    ):
        yield http


async def test_register_login_and_me(client: httpx.AsyncClient, records: dict[str, User]) -> None:
    data = {"email": "Demo@Example.COM", "password": "Ab9!xy"}
    registration = await client.post("/api/v1/auth/register", json=data)
    assert registration.status_code == 201
    assert registration.json()["email"] == "demo@example.com"
    assert registration.json()["role"] == "CUSTOMER"
    assert "password" not in registration.text
    assert records["demo@example.com"].password_hash != data["password"]

    login = await client.post("/api/v1/auth/login", json=data)
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"
    token = login.json()["access_token"]
    me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["id"] == registration.json()["id"]
    assert me.headers["cache-control"] == "no-store"
    assert "password" not in me.text


async def test_duplicate_email_is_rejected(client: httpx.AsyncClient) -> None:
    await client.post(
        "/api/v1/auth/register", json={"email": "demo@example.com", "password": PASSWORD}
    )
    duplicate = await client.post(
        "/api/v1/auth/register", json={"email": "DEMO@example.com", "password": PASSWORD}
    )
    assert duplicate.status_code == 409


@pytest.mark.parametrize("case", ["unknown", "wrong_password", "suspended"])
async def test_bad_login_returns_same_error(
    client: httpx.AsyncClient,
    records: dict[str, User],
    case: str,
) -> None:
    data = {"email": "demo@example.com", "password": PASSWORD}
    await client.post("/api/v1/auth/register", json=data)
    if case == "unknown":
        data["email"] = "missing@example.com"
    elif case == "wrong_password":
        data["password"] = "synthetic-wrong-password"
    else:
        records["demo@example.com"].status = "SUSPENDED"
    result = await client.post("/api/v1/auth/login", json=data)
    assert result.status_code == 401
    assert result.json() == {"detail": "Invalid credentials"}


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": "demo@example.com", "password": "x9!Ab"},
        {"email": "demo@example.com", "password": PASSWORD, "role": "OPERATOR"},
    ],
)
async def test_registration_validation_does_not_echo_password(
    client: httpx.AsyncClient,
    records: dict[str, User],
    payload: dict[str, str],
) -> None:
    result = await client.post("/api/v1/auth/register", json=payload)
    assert result.status_code == 422
    assert payload["password"] not in result.text
    assert not records


@pytest.mark.parametrize("authorization", [None, "Bearer malformed", "Basic synthetic"])
async def test_me_requires_a_valid_token(
    client: httpx.AsyncClient, authorization: str | None
) -> None:
    headers = {} if authorization is None else {"Authorization": authorization}
    response = await client.get("/api/v1/users/me", headers=headers)
    assert response.status_code == 401


async def test_suspending_a_user_blocks_existing_tokens(
    client: httpx.AsyncClient,
    records: dict[str, User],
) -> None:
    data = {"email": "demo@example.com", "password": PASSWORD}
    await client.post("/api/v1/auth/register", json=data)
    token = (await client.post("/api/v1/auth/login", json=data)).json()["access_token"]
    records["demo@example.com"].status = "SUSPENDED"
    result = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert result.status_code == 403


async def test_reload_restores_session_without_exposing_cookie_token(
    client: httpx.AsyncClient,
    browser_sessions: dict[str, LoginSession],
) -> None:
    data = {"email": "demo@example.com", "password": PASSWORD}
    await client.post("/api/v1/auth/register", json=data)
    login = await client.post("/api/v1/auth/login", json=data)
    cookie = login.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert "Max-Age" not in cookie and "expires=" not in cookie.lower()
    raw_token = client.cookies.get("flow_session")
    assert raw_token and raw_token not in login.text
    assert all(record.token_hash != raw_token for record in browser_sessions.values())
    restored = await client.post("/api/v1/auth/refresh")
    assert restored.status_code == 200
    assert restored.json()["idle_timeout_seconds"] == 1800
    access = restored.json()["access_token"]
    assert (
        await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {access}"})
    ).status_code == 200


async def test_logout_revokes_cookie_and_already_issued_access_tokens(
    client: httpx.AsyncClient,
) -> None:
    data = {"email": "demo@example.com", "password": PASSWORD}
    await client.post("/api/v1/auth/register", json=data)
    token = (await client.post("/api/v1/auth/login", json=data)).json()["access_token"]
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    assert (
        await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401


@pytest.mark.parametrize("expired", ["idle", "absolute"])
async def test_server_enforces_deadlines(
    client: httpx.AsyncClient,
    browser_sessions: dict[str, LoginSession],
    expired: str,
) -> None:
    data = {"email": "demo@example.com", "password": PASSWORD}
    await client.post("/api/v1/auth/register", json=data)
    token = (await client.post("/api/v1/auth/login", json=data)).json()["access_token"]
    record = next(iter(browser_sessions.values()))
    if expired == "idle":
        record.last_seen_at = datetime.now(UTC) - timedelta(minutes=31)
    else:
        record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert (
        await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_refresh_blocks_untrusted_origin_and_missing_csrf_header(
    client: httpx.AsyncClient,
) -> None:
    assert (
        await client.post("/api/v1/auth/refresh", headers={"Origin": "https://attacker.invalid"})
    ).status_code == 403
    client.headers.pop("X-Flow-Request")
    assert (await client.post("/api/v1/auth/refresh")).status_code == 403
