"""Readiness failure isolation, safe responses, and lifespan cleanup."""

from unittest.mock import AsyncMock

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from backend.api.core.config import Settings
from backend.database.config import DatabaseSettings


@pytest.mark.parametrize(
    "error",
    [None, SQLAlchemyError("synthetic-secret"), OSError("synthetic-secret"), TimeoutError()],
)
@pytest.mark.asyncio
async def test_readiness_responses_and_shutdown_cleanup(
    monkeypatch: pytest.MonkeyPatch, error: Exception | None
) -> None:
    from backend.api.main import create_app

    application = create_app(
        Settings(environment="test"),
        DatabaseSettings(password=SecretStr("synthetic-password")),
    )
    async with LifespanManager(application):
        database = application.state.database
        probe = AsyncMock(side_effect=error)
        dispose = AsyncMock(wraps=database.dispose)
        monkeypatch.setattr(database, "check_connection", probe)
        monkeypatch.setattr(database, "dispose", dispose)
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://test"
        ) as client:
            response = await client.get("/api/v1/health/ready")
            assert response.status_code == (200 if error is None else 503)
            assert response.json() == {"status": "ok" if error is None else "unavailable"}
            assert response.headers["cache-control"] == "no-store"
            assert "synthetic-secret" not in response.text
            assert (await client.get("/api/v1/health/live")).status_code == 200
        probe.assert_awaited_once()
    dispose.assert_awaited_once()
