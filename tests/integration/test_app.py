"""HTTP contracts for the initial API application."""

from typing import Literal

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from backend.api.core.config import Settings
from backend.database.config import DatabaseSettings


@pytest.mark.parametrize("environment", ["development", "test", "production"])
@pytest.mark.asyncio
async def test_liveness_and_documentation_visibility(
    environment: Literal["development", "test", "production"],
) -> None:
    # Import after fixtures isolate the working directory from the real .env.
    from backend.api.main import create_app

    settings = Settings(environment=environment)
    application = create_app(settings, DatabaseSettings(password=SecretStr("synthetic-password")))
    async with (
        LifespanManager(application),
        AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client,
    ):
        response = await client.get("/api/v1/health/live")

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert response.headers["cache-control"] == "no-store"
        expected_status = 200 if environment == "development" else 404
        assert (await client.get("/docs")).status_code == expected_status
        schema_response = await client.get("/openapi.json")
        assert schema_response.status_code == expected_status
        if environment == "development":
            assert "/api/v1/health/live" in schema_response.json()["paths"]
