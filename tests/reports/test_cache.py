"""Snapshot invalidation, bypassing all inference on reuse, and safe concurrent generation."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from agent.spending import ExpenseGroup
from backend.api.application.reports import ReportInProgress, get_or_create_report
from backend.api.integrations.llm import LLMSettings, OllamaClient
from backend.database.models import User
from mcp.tools import ToolContext
from tests.reports.fakes import MemoryReports

pytestmark = pytest.mark.asyncio


def context(owner=None, today=date(2026, 12, 4)):
    return ToolContext(
        AsyncMock(spec=AsyncSession),
        User(id=owner or uuid4(), role="CUSTOMER", status="ACTIVE"),
        today,
    )


def expense(month, amount, category="카페", count=1):
    return ExpenseGroup(
        date.fromisoformat(month + "-03"), category, "합성", Decimal(amount), count, Decimal(amount)
    )


def envelope(data):
    return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(data)}})


class Model:
    def __init__(self):
        self.calls = 0
        self.available = True
        self.started = None
        self.finish = None
        self.client = OllamaClient(
            LLMSettings(_env_file=None), transport=httpx.MockTransport(self.handle)
        )

    async def handle(self, request):
        self.calls += 1
        if self.started is not None:
            self.started.set()
            await self.finish.wait()
        if not self.available:
            return httpx.Response(503)
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        if "available_tools" in data:
            return envelope(
                {
                    "calls": [
                        {"name": tool["name"], "arguments": {"month": data["month"]}}
                        for tool in data["available_tools"]
                    ]
                }
            )
        return envelope({"paragraphs": ["{{overview}}", "{{driver}}", "{{saving_options}}"]})


@pytest.fixture
def data(monkeypatch):
    rows = [expense("2026-10", 100), expense("2026-11", 150), expense("2026-12", 200)]
    monkeypatch.setattr(
        "mcp.resources.mydata.expense_groups", AsyncMock(side_effect=lambda *args: list(rows))
    )
    return rows


async def test_unchanged_values_reuse_database_report_without_any_model_calls(data):
    model, store, ctx = Model(), MemoryReports(), context()
    try:
        first = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert first["cache_status"] == "created" and model.calls == 2
        again = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert again["cache_status"] == "cached" and model.calls == 2
        assert again["id"] == first["id"] and again["generated_at"] == first["generated_at"]
        assert again["paragraphs"] == first["paragraphs"] and len(store.records) == 1
    finally:
        await model.client.close()


@pytest.mark.parametrize("change", ["current_amount", "previous_amount", "category", "count"])
async def test_changed_inputs_automatically_generate_a_new_version(data, change):
    model, store, ctx = Model(), MemoryReports(), context()
    try:
        first = await get_or_create_report(model.client, ctx, store, "2026-11")
        if change == "current_amount":
            data[1] = expense("2026-11", 180)
        elif change == "previous_amount":
            data[0] = expense("2026-10", 80)
        elif change == "category":
            data[1] = expense("2026-11", 150, category="식비")
        else:
            data[1] = expense("2026-11", 150, count=2)
        changed = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert changed["cache_status"] == "created" and changed["id"] != first["id"]
        assert model.calls == 4 and len(store.records) == 2
    finally:
        await model.client.close()


async def test_calendar_change_invalidates_current_month_but_not_completed_month(data):
    model, store, ctx = Model(), MemoryReports(), context()
    owner = ctx.user.id
    try:
        completed = await get_or_create_report(model.client, ctx, store, "2026-11")
        current = await get_or_create_report(model.client, ctx, store, "2026-12")
        next_day = context(owner, date(2026, 12, 5))
        reused = await get_or_create_report(model.client, next_day, store, "2026-11")
        refreshed = await get_or_create_report(model.client, next_day, store, "2026-12")
        assert reused["id"] == completed["id"] and reused["cache_status"] == "cached"
        assert refreshed["id"] != current["id"] and refreshed["comparison_days"] == 5
        assert model.calls == 6
    finally:
        await model.client.close()


async def test_model_revision_prompt_version_and_manual_refresh_create_new_reports(
    data, monkeypatch
):
    model, store, ctx = Model(), MemoryReports(), context()
    try:
        first = await get_or_create_report(model.client, ctx, store, "2026-11")
        forced = await get_or_create_report(model.client, ctx, store, "2026-11", force=True)
        assert first["id"] != forced["id"]
        model.client.settings.model_revision = "weights-v2"
        revision = await get_or_create_report(model.client, ctx, store, "2026-11")
        monkeypatch.setattr("backend.api.application.reports.REPORT_PROMPT_VERSION", "spending-v2")
        prompt = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert len({first["id"], forced["id"], revision["id"], prompt["id"]}) == 4
        assert model.calls == 8
        assert (await store.find_id(ctx.user.id, store.records[0].id)).payload == store.records[
            0
        ].payload
    finally:
        await model.client.close()


async def test_concurrent_request_waits_without_duplicate_inference(data):
    model, store, ctx = Model(), MemoryReports(), context()
    model.started, model.finish = asyncio.Event(), asyncio.Event()
    first = asyncio.create_task(get_or_create_report(model.client, ctx, store, "2026-11"))
    try:
        await asyncio.wait_for(model.started.wait(), timeout=1)
        with pytest.raises(ReportInProgress):
            await get_or_create_report(model.client, context(ctx.user.id), store, "2026-11")
        assert model.calls == 1
        model.finish.set()
        saved = await first
        reused = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert reused["id"] == saved["id"] and model.calls == 2
        assert not store.claims
    finally:
        model.finish.set()
        await first
        await model.client.close()


async def test_model_outage_fallback_is_reused_briefly_then_retried(data, monkeypatch):
    clock = [datetime(2026, 12, 4, tzinfo=UTC)]
    monkeypatch.setattr("backend.api.application.reports.utc_now", lambda: clock[0])
    model, store, ctx = Model(), MemoryReports(), context()
    model.available = False
    try:
        fallback = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert fallback["status"] == "fallback"
        model.available = True
        reused = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert reused["id"] == fallback["id"] and model.calls == 1
        clock[0] += timedelta(seconds=61)
        recovered = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert recovered["status"] == "generated" and recovered["id"] != fallback["id"]
        assert model.calls == 3
    finally:
        await model.client.close()


async def test_persistence_failure_releases_claim_and_never_returns_a_fake_saved_report(data):
    store, ctx = MemoryReports(), context()
    store.fail_save = True
    with pytest.raises(OSError):
        await get_or_create_report(None, ctx, store, "2026-11")
    assert not store.records and not store.claims
    store.fail_save = False
    assert (await get_or_create_report(None, ctx, store, "2026-11"))["cache_status"] == "created"


async def test_other_user_cannot_reuse_or_open_a_report(data):
    store, a, b = MemoryReports(), context(), context()
    first = await get_or_create_report(None, a, store, "2026-11")
    second = await get_or_create_report(None, b, store, "2026-11")
    assert first["id"] != second["id"]
    assert await store.find_id(b.user.id, store.records[0].id) is None
    assert len(await store.history(b.user.id, "2026-11")) == 1


async def test_reverted_values_reuse_the_matching_older_version(data):
    model, store, ctx = Model(), MemoryReports(), context()
    try:
        first = await get_or_create_report(model.client, ctx, store, "2026-11")
        original = data[1]
        data[1] = expense("2026-11", 180)
        await get_or_create_report(model.client, ctx, store, "2026-11")
        data[1] = original
        restored = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert restored["id"] == first["id"] and restored["cache_status"] == "cached"
        assert model.calls == 4
    finally:
        await model.client.close()


async def test_actual_system_prompt_text_change_invalidates_a_saved_report(data, monkeypatch):
    from dataclasses import replace

    from agent.report.agent import SPEC

    model, store, ctx = Model(), MemoryReports(), context()
    try:
        first = await get_or_create_report(model.client, ctx, store, "2026-11")
        changed = replace(SPEC, report_format=SPEC.report_format + "\n중요한 비교부터 설명한다.")
        monkeypatch.setattr("backend.api.application.reports.SPEC", changed)
        monkeypatch.setattr("agent.report.agent.SPEC", changed)
        updated = await get_or_create_report(model.client, ctx, store, "2026-11")
        assert updated["id"] != first["id"] and updated["cache_status"] == "created"
        assert model.calls == 4
    finally:
        await model.client.close()
