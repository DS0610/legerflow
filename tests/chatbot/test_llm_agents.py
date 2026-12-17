"""Model/tool boundaries, factual grounding and owner-scoped report APIs."""

import asyncio
import json
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from agent.chatbot.agent import SPEC as CHAT_SPEC
from agent.report.agent import SPEC as REPORT_SPEC
from agent.report.agent import create_report, report_facts
from agent.runtime import write_grounded
from agent.spending import ExpenseGroup, analyze_spending
from backend.api.auth.dependencies import get_current_user
from backend.api.core.config import Settings
from backend.api.dependencies import get_session
from backend.api.integrations.llm import LLMSettings, LLMUnavailable, OllamaClient, get_llm
from backend.api.main import create_app
from backend.api.routes.reports import get_report_repository
from backend.database.models import User
from mcp.contracts import QueryArguments
from mcp.tools import ToolContext, get_category_savings, get_monthly_spending, use_tool
from tests.reports.fakes import MemoryReports

pytestmark = pytest.mark.asyncio
TODAY = date(2026, 12, 4)


def client_for(handler, **settings):
    return OllamaClient(
        LLMSettings(_env_file=None, **settings), transport=httpx.MockTransport(handler)
    )


def reply(data, **extra):
    return httpx.Response(
        200, json={"done": True, "message": {"content": json.dumps(data)}, **extra}
    )


def tool_context():
    return ToolContext(
        AsyncMock(spec=AsyncSession),
        User(id=uuid4(), role="CUSTOMER", status="ACTIVE"),
        TODAY,
    )


def groups():
    return [
        ExpenseGroup(date(2026, 10, 2), "카페", "합성", Decimal(100000), 10, Decimal(10000)),
        ExpenseGroup(date(2026, 11, 2), "카페", "합성", Decimal(150000), 10, Decimal(15000)),
    ]


async def test_model_reads_db_result_after_selecting_only_chat_tools(monkeypatch):
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        assert body["model"] == "qwen3:4b"
        assert body["think"] is False and body["stream"] is False
        system = body["messages"][0]["content"]
        assert "[Persona]" in system and "[Step-by-Step]" in system
        assert "[MCP Tools]" in system and "[Report Format]" in system
        assert "get_category_savings" not in system
        data = json.loads(body["messages"][1]["content"])
        if len(calls) == 1:
            assert {tool["name"] for tool in data["available_tools"]} == set(CHAT_SPEC.use_tool)
            return reply(
                {
                    "calls": [
                        {
                            "name": "query_mydata",
                            "arguments": {
                                "topic": "expense",
                                "month": "2026-11",
                                "category": "카페",
                            },
                        }
                    ]
                }
            )
        assert "150,000원" in str(data["facts"])
        return reply({"paragraphs": ["{{fact_0}}", "{{fact_1}}"]})

    from agent.chatbot.data.models import PersonalFacts

    async def loader(session, user, plan, question, today, account_id):
        assert user.id == owner.id and today == TODAY
        return plan, PersonalFacts(
            [], "0", report=analyze_spending(groups(), "2026-11", today=TODAY)
        )

    monkeypatch.setattr("mcp.resources.mydata.load_personal_facts", loader)
    session = AsyncMock(spec=AsyncSession)
    owner = User(id=uuid4(), role="CUSTOMER", status="ACTIVE")
    app = create_app(Settings(environment="test"))
    model = client_for(handler)
    app.dependency_overrides[get_llm] = lambda: model
    app.dependency_overrides[get_current_user] = lambda: owner
    app.dependency_overrides[get_session] = lambda: session

    # Fix the route clock without depending on the developer's current month.
    class Clock:
        @classmethod
        def now(cls, zone):
            from datetime import datetime

            return datetime(2026, 12, 4, tzinfo=zone)

    monkeypatch.setattr("backend.api.routes.chatbot.datetime", Clock)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        response = await http.post(
            "/api/v1/chatbot/messages", json={"question": "지난달 카페 소비"}
        )
    await model.close()
    assert response.status_code == 200
    assert response.json()["llm_status"] == "generated"
    assert "150,000원" in response.json()["paragraphs"][0]
    assert response.json()["context"]["category"] == "카페"
    assert len(calls) == 2
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


async def test_report_tools_bind_owner_and_compute_exact_optional_savings(monkeypatch):
    context = tool_context()
    reader = AsyncMock(return_value=groups())
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", reader)
    from mcp.contracts import MonthArguments

    report = await get_monthly_spending(MonthArguments(month="2026-11"), context)
    savings = await get_category_savings(MonthArguments(month="2026-11"), context)
    assert all(call.args[1] == context.user.id for call in reader.await_args_list)
    assert "merchants" not in report
    assert report["change_amount"] == "50000" and report["change_percent"] == "50.0"
    assert savings["scenarios"][1] == {
        "category": "카페",
        "current_amount": "150000",
        "reduction_percent": 20,
        "saving": "30000",
        "reduced_amount": "120000",
    }
    context.session.commit.assert_not_awaited()


async def test_tool_allowlist_and_identity_injection_are_rejected_before_db_access():
    context = tool_context()
    for name, arguments in [
        ("query_mydata", {"topic": "balance", "month": "2026-11"}),
        ("get_monthly_spending", {"month": "2026-11", "user_id": str(uuid4())}),
        ("get_monthly_spending", {"month": "2026-11", "sql": "DELETE FROM accounts"}),
    ]:
        with pytest.raises(ValueError):
            await use_tool(name, arguments, allowed=REPORT_SPEC.use_tool, context=context)
    context.session.execute.assert_not_awaited()


@pytest.mark.parametrize(
    "arguments",
    [
        {"month": "2026-13"},
        {"month": "2026-02", "day": 30},
        {"month": "2026-11", "minimum": "100", "maximum": "10"},
        {"month": "2026-11", "account_id": str(uuid4())},
        {"month": "2026-11", "limit": 21},
    ],
)
async def test_model_filters_are_validated(arguments):
    with pytest.raises(ValueError):
        QueryArguments.model_validate({"topic": "transactions", **arguments})


@pytest.mark.parametrize(
    "paragraphs",
    [
        ["{{total}} 999999원을 절약합니다."],
        ["{{unknown}}"],
        ["숫자가 없는 추측입니다."],
        ["{{total}}\n줄 추가"],
        ["{{total}} " + chr(0x1F600)],
        ["{{total}} ^^"],
    ],
)
async def test_unbacked_numbers_missing_evidence_and_bad_line_counts_are_rejected(paragraphs):
    model = client_for(lambda request: reply({"paragraphs": paragraphs}))
    try:
        with pytest.raises(LLMUnavailable):
            await write_grounded(
                model,
                REPORT_SPEC,
                question="요약",
                facts={"total": "100원"},
                line_count=1,
                required=("total",),
            )
    finally:
        await model.close()


async def test_live_report_model_selects_tools_reads_comparison_and_writes_four_lines(monkeypatch):
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", AsyncMock(return_value=groups()))
    seen = []

    def handler(request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        seen.append(data)
        if "available_tools" in data:
            assert {tool["name"] for tool in data["available_tools"]} == set(REPORT_SPEC.use_tool)
            return reply(
                {
                    "calls": [
                        {"name": name, "arguments": {"month": "2026-11"}}
                        for name in REPORT_SPEC.use_tool
                    ]
                }
            )
        assert "50,000원" in data["facts"]["overview"]
        assert "증가에 가장 크게" in data["facts"]["driver"]
        assert len(data["facts"]) == 7
        assert "comparison" not in data["facts"]  # Already included in overview.
        return reply(
            {"paragraphs": ["{{overview}}", "{{driver}}", "{{saving_options}}", "{{daily}}"]}
        )

    model = client_for(handler)
    context = tool_context()
    try:
        result = await create_report(model, context, "2026-11", 4)
    finally:
        await model.close()
    assert result["status"] == "generated" and result["line_count"] == 4
    assert "30,000원" in result["paragraphs"][2]
    assert len(seen) == 2
    context.session.rollback.assert_awaited_once()
    context.session.commit.assert_not_awaited()


@pytest.mark.parametrize("kind", ["unavailable", "wrong_month", "foreign_tool"])
async def test_report_failure_or_invalid_tool_plan_falls_back_without_changing_month(
    monkeypatch, kind
):
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", AsyncMock(return_value=groups()))

    def handler(request):
        if kind == "unavailable":
            return httpx.Response(503)
        return reply(
            {
                "calls": [
                    {
                        "name": "query_mydata" if kind == "foreign_tool" else name,
                        "arguments": {"month": "2026-10" if kind == "wrong_month" else "2026-11"},
                    }
                    for name in REPORT_SPEC.use_tool
                ]
            }
        )

    model = client_for(handler)
    try:
        result = await create_report(model, tool_context(), "2026-11", 3)
    finally:
        await model.close()
    assert result["month"] == "2026-11" and result["status"] == "fallback"
    assert result["line_count"] == 3 and "150,000원" in result["paragraphs"][0]


async def test_ollama_total_timeout_is_bounded():
    async def slow(request):
        await asyncio.sleep(0.1)
        return reply({"calls": []})

    model = client_for(slow, timeout_seconds=0.01)
    try:
        from mcp.contracts import ToolPlan

        with pytest.raises(LLMUnavailable):
            await model.generate(ToolPlan, "role", {})
    finally:
        await model.close()


async def test_llm_timings_do_not_log_prompts_or_financial_data(caplog):
    import logging

    from agent.runtime import GroundedText

    def handler(request):
        body = json.loads(request.content)
        assert body["keep_alive"] == "12m"
        assert body["think"] is False
        assert json.loads(body["messages"][1]["content"]) == {"private": "private-financial-data"}
        return reply(
            {"paragraphs": ["private-response-data"]},
            load_duration=12_000_000,
            prompt_eval_duration=24_000_000,
            eval_duration=36_000_000,
            prompt_eval_count=120,
            eval_count=9,
        )

    model = client_for(handler, keep_alive_minutes=12)
    try:
        with caplog.at_level(logging.INFO, logger="backend.api.integrations.llm"):
            await model.generate(
                GroundedText, "private-system-prompt", {"private": "private-financial-data"}
            )
    finally:
        await model.close()
    assert "load_ms=12.0 prompt_ms=24.0 generation_ms=36.0" in caplog.text
    assert "queue_ms=" in caplog.text and "request_ms=" in caplog.text
    assert "input_tokens=120 output_tokens=9 output_tokens_per_second=250.0" in caplog.text
    assert "private-financial-data" not in caplog.text
    assert "private-system-prompt" not in caplog.text
    assert "private-response-data" not in caplog.text


async def test_partial_month_uses_same_days_and_missing_history_does_not_invent_comparison():
    from dataclasses import asdict

    current = analyze_spending(groups(), "2026-11", today=date(2026, 11, 4))
    facts = report_facts(asdict(current), {"scenarios": []})
    assert "첫 4일" in facts["comparison"]
    empty = analyze_spending([], "2026-11", today=TODAY)
    assert "기록이 부족" in report_facts(asdict(empty), {"scenarios": []})["comparison"]


async def test_report_api_authentication_validation_and_safe_db_failure(monkeypatch):
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_report_repository] = lambda: MemoryReports()
    context = tool_context()
    app.dependency_overrides[get_session] = lambda: context.session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        assert (await http.get("/api/v1/my-data/report")).status_code == 401
        app.dependency_overrides[get_current_user] = lambda: context.user
        assert (await http.get("/api/v1/my-data/report?lines=7")).status_code == 422
        assert (await http.get("/api/v1/my-data/report?month=2026-13")).status_code == 422
        monkeypatch.setattr("mcp.resources.mydata.expense_groups", AsyncMock(return_value=groups()))
        response = await http.get("/api/v1/my-data/report?month=2026-11&lines=5")
        assert response.status_code == 200 and response.json()["line_count"] == 5
        assert response.headers["cache-control"] == "no-store"
        monkeypatch.setattr(
            "mcp.resources.mydata.expense_groups",
            AsyncMock(side_effect=OperationalError("private", {}, Exception("secret"))),
        )
        response = await http.get("/api/v1/my-data/report?month=2026-11")
        assert response.status_code == 503
        assert "private" not in response.text and "secret" not in response.text


async def test_resource_http_routes_enforce_authentication_schema_and_owner(monkeypatch):
    app = create_app(Settings(environment="test"))
    context = tool_context()
    app.dependency_overrides[get_session] = lambda: context.session
    reader = AsyncMock(return_value=groups())
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", reader)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        path = "/api/v1/mcp/resources/get_monthly_spending"
        assert (await http.post(path, json={"month": "2026-11"})).status_code == 401
        app.dependency_overrides[get_current_user] = lambda: context.user
        assert (
            await http.post(
                path,
                json={
                    "month": "2026-11",
                    "user_id": str(uuid4()),
                },
            )
        ).status_code == 422
        reader.assert_not_awaited()
        response = await http.post(path, json={"month": "2026-11"})
        assert response.status_code == 200 and response.json()["total"] == "150000"
        assert response.headers["cache-control"] == "no-store"
        assert reader.await_args.args[1] == context.user.id
        assert "REPEATABLE READ, READ ONLY" in str(context.session.execute.await_args.args[0])
        context.session.commit.assert_not_awaited()


async def test_stored_chat_uses_model_then_replays_without_reinvoking_tools(monkeypatch):
    from agent.chatbot.data.models import PersonalFacts
    from backend.api.routes.chat_conversations import get_conversations
    from tests.chatbot.fakes import memory_store

    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        data = json.loads(body["messages"][1]["content"])
        if "available_tools" in data:
            return reply(
                {
                    "calls": [
                        {
                            "name": "query_mydata",
                            "arguments": {
                                "topic": "balance",
                                "month": "2026-11",
                            },
                        }
                    ]
                }
            )
        return reply({"paragraphs": ["{{fact_0}}"]})

    app = create_app(Settings(environment="test"))
    context = tool_context()
    model = client_for(handler)
    store = memory_store()
    app.dependency_overrides[get_llm] = lambda: model
    app.dependency_overrides[get_session] = lambda: context.session
    app.dependency_overrides[get_current_user] = lambda: context.user
    app.dependency_overrides[get_conversations] = lambda: store
    monkeypatch.setattr(
        "backend.api.routes.chat_conversations.find_summary", AsyncMock(return_value=None)
    )
    loader = AsyncMock(
        side_effect=lambda session, user, plan, *args: (plan, PersonalFacts([], "100"))
    )
    monkeypatch.setattr("mcp.resources.mydata.load_personal_facts", loader)
    payload = {"question": "내 잔액", "conversation_id": str(uuid4()), "request_id": str(uuid4())}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            first = await http.post("/api/v1/chatbot/conversations/messages", json=payload)
            assert first.status_code == 200 and first.json()["llm_status"] == "generated"
            second = await http.post("/api/v1/chatbot/conversations/messages", json=payload)
            assert second.json() == first.json()
            assert len(calls) == 2 and loader.await_count == 1
    finally:
        await model.close()
    context.session.commit.assert_not_awaited()


async def test_category_comparison_uses_same_window_when_previous_month_is_shorter(monkeypatch):
    context = ToolContext(tool_context().session, tool_context().user, date(2026, 3, 30))
    data = [
        ExpenseGroup(date(2026, 2, 28), "카페", "합성", Decimal(100), 1, Decimal(100)),
        ExpenseGroup(date(2026, 3, 28), "카페", "합성", Decimal(150), 1, Decimal(150)),
        ExpenseGroup(date(2026, 3, 30), "카페", "합성", Decimal(1000), 1, Decimal(1000)),
    ]
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", AsyncMock(return_value=data))
    from mcp.contracts import MonthArguments

    result = await get_monthly_spending(MonthArguments(month="2026-03"), context)
    assert result["total"] == "1150" and result["comparison_days"] == 28
    assert result["category_comparisons"][0] == {
        "category": "카페",
        "current_amount": "150",
        "previous_amount": "100",
        "change_amount": "50",
        "change_percent": "50.0",
        "increase_share_percent": "100.0",
    }


@pytest.mark.parametrize("invalid", ["missing_driver", "budget_claim"])
async def test_report_requires_category_attribution_and_rejects_unset_budget_claims(
    monkeypatch, invalid, caplog
):
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", AsyncMock(return_value=groups()))

    def handler(request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        if "available_tools" in data:
            return reply(
                {
                    "calls": [
                        {"name": name, "arguments": {"month": "2026-11"}}
                        for name in REPORT_SPEC.use_tool
                    ]
                }
            )
        return reply(
            {
                "paragraphs": [
                    "{{overview}} 예산을 초과했습니다."
                    if invalid == "budget_claim"
                    else "{{overview}}",
                    "{{driver}}" if invalid == "budget_claim" else "{{daily}}",
                    "{{saving_options}}",
                ]
            }
        )

    model = client_for(handler)
    try:
        result = await create_report(model, tool_context(), "2026-11", 3)
    finally:
        await model.close()
    assert result["status"] == "fallback"
    assert "카페" in result["paragraphs"][1] and "50,000원" in result["paragraphs"][1]
    assert "10%" in result["paragraphs"][2] and "20%" in result["paragraphs"][2]
    assert "예산" not in "".join(result["paragraphs"])
    reason = "missing_required_facts" if invalid == "missing_driver" else "unset_budget_claim"
    assert f"Report fallback stage=writing reason={reason}" in caplog.text


@pytest.mark.parametrize(
    "paragraph", ["{{overview}} 999원", "{{foreign}}", "{{overview}} " + "가" * 70]
)
async def test_report_schema_rejects_unbounded_or_unbacked_drafts(paragraph):
    from agent.report.contracts import ReportText

    model = client_for(
        lambda request: reply({"paragraphs": [paragraph, "{{driver}}", "{{saving_options}}"]})
    )
    try:
        with pytest.raises(LLMUnavailable) as error:
            await model.generate(ReportText, "role", {})
        assert error.value.reason == "invalid_output_schema"
    finally:
        await model.close()


async def test_default_report_and_graph_use_current_month_but_respect_explicit_month(monkeypatch):
    from datetime import datetime

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 4, 13, tzinfo=tz)

    monkeypatch.setattr("backend.api.routes.ledger.datetime", Clock)
    monkeypatch.setattr("backend.api.routes.reports.datetime", Clock)
    data = [
        ExpenseGroup(date(2026, 10, 3), "카페", "합성", Decimal(2000), 1, Decimal(2000)),
        ExpenseGroup(date(2026, 11, 3), "카페", "합성", Decimal(3000), 1, Decimal(3000)),
        ExpenseGroup(date(2026, 11, 15), "카페", "합성", Decimal(50000), 1, Decimal(50000)),
        ExpenseGroup(date(2026, 12, 3), "카페", "합성", Decimal(5000), 1, Decimal(5000)),
    ]
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", AsyncMock(return_value=data))
    monkeypatch.setattr("backend.api.routes.ledger.expense_groups", AsyncMock(return_value=data))
    context = tool_context()
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_report_repository] = lambda: MemoryReports()
    app.dependency_overrides[get_current_user] = lambda: context.user
    app.dependency_overrides[get_session] = lambda: context.session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        for path in ("/api/v1/my-data/report", "/api/v1/my-data/analysis"):
            current = (await http.get(path)).json()
            assert current["month"] == "2026-12" and current["previous_month"] == "2026-11"
            assert current["comparison_basis"] == "same_days" and current["comparison_days"] == 4
            if path.endswith("/analysis"):
                assert current["previous_total"] == "3000" and current["change_amount"] == "2000"
            else:
                assert current["category_comparisons"][0]["change_amount"] == "2000"
            selected = (await http.get(path + "?month=2026-11")).json()
            assert selected["month"] == "2026-11" and selected["previous_month"] == "2026-10"
            assert selected["comparison_basis"] == "full_month"


async def test_model_chooses_report_length_when_no_length_is_requested(monkeypatch):
    monkeypatch.setattr("mcp.resources.mydata.expense_groups", AsyncMock(return_value=groups()))

    def handler(request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        if "available_tools" in data:
            return reply(
                {
                    "calls": [
                        {"name": name, "arguments": {"month": "2026-11"}}
                        for name in REPORT_SPEC.use_tool
                    ]
                }
            )
        assert data["line_count"] is None
        assert data["min_paragraphs"] == 3 and data["max_paragraphs"] == 6
        return reply(
            {
                "paragraphs": [
                    "{{overview}}",
                    "{{driver}}",
                    "{{saving_options}}",
                    "{{detail}}",
                    "{{category_focus}}",
                    "{{basis}}",
                ]
            }
        )

    model = client_for(handler)
    try:
        result = await create_report(model, tool_context(), "2026-11")
    finally:
        await model.close()
    assert result["status"] == "generated" and result["line_count"] == 6
