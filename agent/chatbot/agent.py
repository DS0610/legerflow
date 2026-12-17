"""Chat agent: choose permitted read tools, inspect results, then write an answer."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import text

from agent.chatbot.data.models import QuestionPlan
from agent.chatbot.data.responder import render_answer
from agent.runtime import AgentSpec, select_tools, write_grounded
from backend.api.integrations.llm import LLMUnavailable, OllamaClient
from mcp.contracts import HelpArguments, QueryArguments, ToolCall
from mcp.tools import ToolContext, use_tool

SPEC = AgentSpec(
    role=(
        "당신은 FLOW의 개인 금융 도우미 에이전트입니다. "
        "로그인한 고객의 계좌·잔액·수입·소비·거래 내역을 쉽게 설명합니다. "
        "[MCP Tools], [Step-by-Step], [Report Format]에 따라 행동합니다. "
        "도구가 반환한 실제 수치와 서비스 이용안내만 근거로 사용합니다."
    ),
    steps=(
        "질문·오늘 날짜·이전 조회 조건을 확인한다. 월 생략 시 직전 완료 월을 사용한다.",
        "금융 질문은 query_mydata, 이용 방법은 search_help 하나를 선택한다.",
        "도구 결과의 기간·금액·비교 근거·기록 유무를 확인한다.",
        "조회한 수치로 간단히 답한다. 이체·수정·타인 조회를 실행하지 않는다.",
    ),
    use_tool=("query_mydata", "search_help"),
    report_format=(
        "1) 첫 문단에서 질문한 기간과 핵심 결과를 답한다.\n"
        "2) 필요한 분류별 금액·거래 내역·전월 비교 근거를 덧붙인다.\n"
        "3) 현재 잔액과 과거 소비를 구분하고 비교 기록 부족을 명시한다.\n"
        "4) 이용 방법은 실제 FAQ의 설명과 안내 경로를 사용한다.\n"
        "금융 사실은 제공된 근거 토큰으로 인용한다. 출력 문단 수는 호출 지시를 따른다."
    ),
)


def get_agent_role_prompt() -> str:
    """Return the chatbot SYSTEM prompt used by planning and answer generation."""
    return SPEC.get_agent_role_prompt()


async def respond(
    client: OllamaClient,
    context: ToolContext,
    baseline: QuestionPlan,
    previous: QuestionPlan | None,
    *,
    snapshot_started: bool,
) -> dict[str, Any]:
    status = "generated"
    data = asdict(baseline)
    data.pop("account_id")
    default = ToolCall(
        name="search_help" if baseline.topic == "faq" else "query_mydata",
        arguments={} if baseline.topic == "faq" else data,
    )
    chosen = default
    protected = baseline.topic in ("refusal", "action")
    if not protected:
        previous_data = asdict(previous) if previous else None
        if previous_data:
            previous_data.pop("account_id")
        try:
            selection = await select_tools(
                client,
                SPEC,
                {
                    "question": context.question,
                    "today": context.today.isoformat(),
                    "previous_query": previous_data,
                    "suggested_query": data,
                },
            )
            if len(selection.calls) != 1:
                raise ValueError("Choose exactly one chat tool")
            chosen = selection.calls[0]
            if chosen.name == "query_mydata":
                parsed = QueryArguments.model_validate(chosen.arguments)
                if parsed.topic in ("faq", "action", "refusal"):
                    raise ValueError("Invalid personal-data topic")
            else:
                HelpArguments.model_validate(chosen.arguments)
        except LLMUnavailable, ValueError, ValidationError:
            chosen, status = default, "fallback"
    if protected:
        reply = {
            "answer": asdict(render_answer(baseline, None, as_of=datetime.now(UTC).isoformat())),
            "context": asdict(baseline),
        }
    else:
        try:
            if not snapshot_started and chosen.name == "query_mydata":
                await context.session.execute(
                    text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                )
            reply = await use_tool(
                chosen.name, chosen.arguments, allowed=SPEC.use_tool, context=context
            )
        finally:
            # No DB transaction is retained during answer generation.
            if snapshot_started or chosen.name == "query_mydata":
                await context.session.rollback()
    if "answer" in reply:
        answer = reply["answer"]
        plan_data = reply["context"]
    else:
        answer = {
            **asdict(
                render_answer(
                    QuestionPlan("faq", baseline.month), None, as_of=datetime.now(UTC).isoformat()
                )
            ),
            **reply,
        }
        plan_data = asdict(QuestionPlan("faq", baseline.month))
    facts = {f"fact_{index}": value for index, value in enumerate(answer["paragraphs"])}
    if status == "generated":
        try:
            answer["paragraphs"] = await write_grounded(
                client,
                SPEC,
                question=context.question,
                facts=facts,
                line_count=min(len(facts), 5),
                required=("fact_0",),
            )
        except LLMUnavailable:
            status = "fallback"
    return {
        **answer,
        "source": answer["source"]
        + (" · AI 응답 대신 조회 결과 제공" if status == "fallback" else ""),
        "context": plan_data,
        "llm_status": status,
        "model": client.settings.model if status == "generated" else None,
    }
