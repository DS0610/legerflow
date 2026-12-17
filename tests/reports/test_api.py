"""Authenticated cache reads, explicit refresh, generation polling and saved history."""

from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest

from agent.report.agent import load_report_inputs
from backend.api.application.reports import report_identity, utc_now
from backend.api.auth.dependencies import get_current_user
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.api.main import create_app
from backend.api.routes.reports import get_report_repository
from tests.reports.fakes import MemoryReports
from tests.reports.test_cache import context, expense

pytestmark = pytest.mark.asyncio


async def test_cache_refresh_and_history_are_owner_scoped_and_preserve_written_dates(monkeypatch):
    ctx, store = context(), MemoryReports()
    monkeypatch.setattr(
        "mcp.resources.mydata.expense_groups",
        AsyncMock(
            return_value=[
                expense("2026-10", 100),
                expense("2026-11", 150),
            ]
        ),
    )
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_session] = lambda: ctx.session
    app.dependency_overrides[get_report_repository] = lambda: store
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        assert (await http.get("/api/v1/my-data/report")).status_code == 401
        assert (await http.post("/api/v1/my-data/report/refresh", json={})).status_code == 401
        assert (await http.get("/api/v1/my-data/reports")).status_code == 401
        app.dependency_overrides[get_current_user] = lambda: ctx.user
        first_response = await http.get("/api/v1/my-data/report?month=2026-11")
        first = first_response.json()
        assert first_response.status_code == 200 and first["cache_status"] == "created"
        second = (await http.get("/api/v1/my-data/report?month=2026-11")).json()
        assert (
            second["cache_status"] == "cached" and second["generated_at"] == first["generated_at"]
        )
        refreshed = (
            await http.post("/api/v1/my-data/report/refresh?month=2026-11", json={})
        ).json()
        assert refreshed["cache_status"] == "created" and refreshed["id"] != first["id"]
        listing = (await http.get("/api/v1/my-data/reports?month=2026-11")).json()
        assert [row["id"] for row in listing["items"]] == [refreshed["id"], first["id"]]
        historical = await http.get(f"/api/v1/my-data/reports/{first['id']}")
        assert historical.json()["cache_status"] == "historical"
        assert historical.json()["paragraphs"] == first["paragraphs"]
        assert historical.headers["cache-control"] == "no-store"
        assert (
            await http.post("/api/v1/my-data/report/refresh", json={"user_id": str(uuid4())})
        ).status_code == 422
        assert (await http.get("/api/v1/my-data/reports?month=2026-13")).status_code == 422
        assert (await http.get("/api/v1/my-data/reports?limit=21")).status_code == 422
        other = context()
        app.dependency_overrides[get_current_user] = lambda: other.user
        assert (await http.get(f"/api/v1/my-data/reports/{first['id']}")).status_code == 404
        assert (await http.get("/api/v1/my-data/reports")).json()["items"] == []


async def test_pending_generation_returns_retry_metadata_and_refresh_does_not_accept_the_old_report(
    monkeypatch,
):
    ctx, store = context(), MemoryReports()
    monkeypatch.setattr(
        "mcp.resources.mydata.expense_groups", AsyncMock(return_value=[expense("2026-11", 150)])
    )
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_current_user] = lambda: ctx.user
    app.dependency_overrides[get_session] = lambda: ctx.session
    app.dependency_overrides[get_report_repository] = lambda: store
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        first = (await http.get("/api/v1/my-data/report?month=2026-11")).json()
        identity = report_identity(await load_report_inputs(ctx, "2026-11"), None)
        assert await store.claim(
            ctx.user.id,
            "2026-11",
            identity.variant,
            uuid4(),
            utc_now(),
            utc_now() + timedelta(minutes=1),
        )
        pending = await http.post("/api/v1/my-data/report/refresh?month=2026-11", json={})
        assert pending.status_code == 202 and pending.headers["Retry-After"] == "2"
        assert pending.json()["previous_report_id"] == first["id"]
        assert UUID(first["id"]) == store.records[0].id
        assert len(store.records) == 1
