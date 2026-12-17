"""The standalone report benchmark performs inference without touching databases."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.benchmark_report import benchmark
from backend.api.integrations.llm import LLMSettings, OllamaClient

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("available", [True, False])
async def test_benchmark_never_counts_cache_or_fallback_as_success(monkeypatch, capsys, available):
    calls = []

    def handle(request):
        calls.append(request)
        if not available:
            return httpx.Response(503)
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        content = (
            {
                "calls": [
                    {"name": item["name"], "arguments": {"month": data["month"]}}
                    for item in data["available_tools"]
                ]
            }
            if "available_tools" in data
            else {"paragraphs": ["{{overview}}", "{{driver}}", "{{saving_options}}"]}
        )
        return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(content)}})

    settings = LLMSettings(_env_file=None, enabled=True)
    client = OllamaClient(settings, transport=httpx.MockTransport(handle))
    monkeypatch.setattr("backend.api.benchmark_report.LLMSettings", lambda: settings)
    monkeypatch.setattr("backend.api.benchmark_report.OllamaClient", lambda settings: client)
    execute = AsyncMock(side_effect=AssertionError("Benchmark must not query a database"))
    monkeypatch.setattr(AsyncSession, "execute", execute)
    result = await benchmark(2)
    output = capsys.readouterr().out
    execute.assert_not_awaited()
    assert result == (0 if available else 2)
    assert len(calls) == (4 if available else 1)
    assert output.count("status=generated") == (2 if available else 0)
    assert "150,000" not in output
