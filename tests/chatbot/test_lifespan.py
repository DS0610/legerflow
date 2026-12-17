"""API starts and stops its shared conversation resources predictably."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import SecretStr

from backend.api.auth.config import JWTSettings
from backend.api.core.config import Settings
from backend.api.main import create_app
from backend.database.config import DatabaseSettings
from tests.chatbot.fakes import memory_store


@pytest.mark.asyncio
async def test_worker_and_redis_connection_are_closed_on_api_shutdown(monkeypatch):
    store = memory_store()
    database = MagicMock()
    database.dispose = AsyncMock()
    monkeypatch.setattr("backend.api.main.Database", lambda settings: database)
    monkeypatch.setattr("backend.api.main.RedisConversations.connect", lambda settings: store)
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def worker(value, db, *, llm, wake):
        assert value is store and db is database
        assert wake is app.state.chat_archive_wake
        assert llm is app.state.llm
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setattr("backend.api.main.run_worker", worker)
    app = create_app(
        Settings(environment="test"),
        database_settings=DatabaseSettings(
            _env_file=None, password=SecretStr("synthetic-password")
        ),
        jwt_settings=JWTSettings(_env_file=None),
    )
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(started.wait(), timeout=1)
        assert app.state.chat_store is store
    assert stopped.is_set()
    store.connection.aclose.assert_awaited_once()
    database.dispose.assert_awaited_once()


@pytest.mark.asyncio
async def test_missing_optional_driver_does_not_break_unrelated_api_startup(monkeypatch):
    database = MagicMock()
    database.dispose = AsyncMock()
    monkeypatch.setattr("backend.api.main.Database", lambda settings: database)

    def missing(settings):
        raise ModuleNotFoundError("synthetic missing driver")

    monkeypatch.setattr("backend.api.main.RedisConversations.connect", missing)
    app = create_app(
        Settings(environment="test"),
        database_settings=DatabaseSettings(
            _env_file=None, password=SecretStr("synthetic-password")
        ),
        jwt_settings=JWTSettings(_env_file=None),
    )
    async with app.router.lifespan_context(app):
        assert app.state.chat_store is None
    database.dispose.assert_awaited_once()
