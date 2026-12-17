"""Opt-in PostgreSQL persistence and concurrency tests for generated spending reports."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from backend.database.models import JournalEntry, SpendingReportRecord
from backend.database.repositories.spending_reports import ReportRepository
from tests.integration.test_postgres_accounts import owners
from tests.integration.test_postgres_accounts import sessions as sessions

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.environ.get("RUN_POSTGRES_TESTS") != "1",
        reason="Requires explicit PostgreSQL test opt-in",
    ),
]


async def test_report_versions_are_persisted_and_foreign_history_is_inaccessible(sessions):
    owner, other = await owners(sessions)
    now = datetime.now(UTC)
    token = uuid4()
    async with sessions() as session:
        repository = ReportRepository(session)
        assert await repository.claim(
            owner, "2026-11", "v" * 64, token, now, now + timedelta(minutes=1)
        )
        assert not session.in_transaction()
        first = await repository.save(
            owner,
            "2026-11",
            "v" * 64,
            token,
            "f" * 64,
            "p" * 64,
            {"total": "150"},
            {"status": "generated", "model": "qwen3:4b", "paragraphs": ["합성 기록"]},
            now,
        )
        assert first is not None
        token = uuid4()
        assert await repository.claim(
            owner, "2026-11", "v" * 64, token, now, now + timedelta(minutes=1)
        )
        second = await repository.save(
            owner,
            "2026-11",
            "v" * 64,
            token,
            "f" * 64,
            "p" * 64,
            {"total": "150"},
            {"status": "generated", "model": "qwen3:4b", "paragraphs": ["새 합성 기록"]},
            now + timedelta(seconds=1),
        )
        assert second is not None and second.id != first.id
        assert (await repository.find_matching(owner, "2026-11", "f" * 64)).id == second.id
        assert (await repository.find_id(owner, first.id)).payload["paragraphs"] == ["합성 기록"]
        assert await repository.find_id(other, first.id) is None
        assert await repository.history(other, "2026-11") == []
        assert len(await repository.history(owner, "2026-11")) == 2
        record = await session.get(SpendingReportRecord, first.id)
        assert record.input_snapshot == {"total": "150"} and record.prompt_version == "p" * 64
        assert await session.scalar(select(func.count()).select_from(JournalEntry)) == 0


async def test_generation_claim_is_exclusive_and_expired_worker_cannot_publish_or_release_successor(
    sessions,
):
    owner, _ = await owners(sessions)
    now = datetime.now(UTC)
    tokens = [uuid4(), uuid4()]

    async def claim(token):
        async with sessions() as session:
            return await ReportRepository(session).claim(
                owner, "2026-11", "v" * 64, token, now, now + timedelta(seconds=1)
            )

    results = await asyncio.gather(*(claim(token) for token in tokens))
    assert sum(results) == 1
    old = tokens[results.index(True)]
    successor = uuid4()
    async with sessions() as session:
        repository = ReportRepository(session)
        assert await repository.claim(
            owner,
            "2026-11",
            "v" * 64,
            successor,
            now + timedelta(seconds=2),
            now + timedelta(minutes=1),
        )
        payload = {"status": "disabled", "model": None, "paragraphs": ["합성 기록"]}
        assert (
            await repository.save(
                owner, "2026-11", "v" * 64, old, "f" * 64, "p" * 64, {}, payload, now
            )
            is None
        )
        await repository.release(owner, "2026-11", "v" * 64, old)
        saved = await repository.save(
            owner,
            "2026-11",
            "v" * 64,
            successor,
            "f" * 64,
            "p" * 64,
            {},
            payload,
            now + timedelta(seconds=3),
        )
        assert saved is not None
