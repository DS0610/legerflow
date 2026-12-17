"""Actual model dialogue is summarized before durable archival, with safe fallback."""

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from agent.chatbot.memory.models import Conversation, Exchange
from agent.chatbot.memory.summary import summarize_dialogue
from agent.chatbot.memory.worker import archive_due
from backend.api.integrations.llm import LLMSettings, OllamaClient
from tests.chatbot.fakes import memory_store
from tests.chatbot.test_memory import FakeDatabase

pytestmark = pytest.mark.asyncio


def conversation():
    now = datetime.now(UTC)
    return Conversation(
        id=uuid4(),
        user_id=uuid4(),
        created_at=now,
        updated_at=now,
        state="closing",
        exchanges=[
            Exchange(
                request_id=uuid4(),
                question="카페 소비 얼마야?",
                reply={"paragraphs": ["당시 카페 소비는 100원입니다."], "llm_status": "generated"},
                occurred_at=now,
            )
        ],
    )


async def test_worker_summarizes_actual_llm_dialogue_then_commits_before_expiry(monkeypatch):
    record = conversation()

    def handler(request):
        body = json.loads(request.content)
        data = json.loads(body["messages"][1]["content"])
        assert data["dialogue"][0]["question"] == record.exchanges[0].question
        assert "100원" in data["dialogue"][0]["answer"]
        return httpx.Response(
            200,
            json={
                "done": True,
                "message": {
                    "content": json.dumps(
                        {
                            "title": "카페 소비 확인",
                            "paragraphs": ["대화 당시 카페 소비 100원을 확인했습니다."],
                        }
                    )
                },
            },
        )

    model = OllamaClient(LLMSettings(_env_file=None), transport=httpx.MockTransport(handler))
    archive = AsyncMock()
    monkeypatch.setattr("agent.chatbot.memory.worker.archive_summary", archive)
    store = memory_store()
    await store.save(record, "", due_at=record.updated_at.timestamp())
    database = FakeDatabase()
    try:
        assert await archive_due(store, database, record.updated_at, model) == 1
    finally:
        await model.close()
    summary = archive.await_args.args[2]
    assert summary.title == "카페 소비 확인" and "100원" in summary.summary
    assert archive.await_args.kwargs["summary_model"] == "qwen3:4b"
    database.session_object.commit.assert_awaited_once()
    assert store.connection.expiry[store.key(record.user_id, record.id)] == 3600


@pytest.mark.parametrize("mode", ["unavailable", "invented_amount", "decorated"])
async def test_invalid_model_summary_falls_back_without_losing_dialogue(mode):
    record = conversation()

    def handler(request):
        if mode == "unavailable":
            return httpx.Response(503)
        content = "999999원" if mode == "invented_amount" else chr(0x1F600)
        return httpx.Response(
            200,
            json={
                "done": True,
                "message": {
                    "content": json.dumps(
                        {
                            "title": "카페 소비",
                            "paragraphs": [content],
                        }
                    )
                },
            },
        )

    model = OllamaClient(LLMSettings(_env_file=None), transport=httpx.MockTransport(handler))
    try:
        summary, source = await summarize_dialogue(record, model)
    finally:
        await model.close()
    assert source is None and summary.turn_count == 1
    assert record.exchanges[0].reply["paragraphs"] == ["당시 카페 소비는 100원입니다."]
