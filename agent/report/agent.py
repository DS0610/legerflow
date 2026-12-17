"""Compare monthly spending and write a short, evidence-bound report."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text

from agent.report.contracts import REPORT_FACT_KEYS, ReportText
from agent.report.facts import report_facts as report_facts
from agent.runtime import AgentSpec, select_tools, write_grounded
from backend.api.integrations.llm import LLMUnavailable, OllamaClient
from mcp.contracts import MonthArguments
from mcp.tools import ToolContext, use_tool

logger = logging.getLogger(__name__)

SPEC = AgentSpec(
    role=(
        "당신은 FLOW 소비 리포트 에이전트다. "
        "선택 월의 본인 소비를 전월과 비교하고 조회 근거로만 한국어 리포트를 쓴다."
    ),
    steps=(
        "선택 월을 유지해 get_monthly_spending, get_category_savings를 순서대로 한 번씩 선택한다.",
        "조회된 비교 기준·총소비·주요 증감·절약 시나리오를 확인한다.",
        "필수 근거를 모두 인용하고 중복 설명 없이 작성한다.",
    ),
    planning_steps=(
        "입력 month를 그대로 arguments.month로 사용한다.",
        "get_monthly_spending, get_category_savings 순서로 각각 한 번 선택한다. "
        "인자는 month만 넣고 두 호출을 하나의 calls 배열로 반환한다.",
    ),
    writing_steps=(
        "도구 조회는 완료됐다. facts와 required를 읽고 비교 기준·주요 변화·절약 가정을 확인한다.",
        "필수 근거를 모두 포함하되 같은 내용은 한 번만 설명한다. 추가 도구 요청은 하지 않는다.",
    ),
    use_tool=("get_monthly_spending", "get_category_savings"),
    report_format=(
        "- overview(총소비·전월 비교), driver(주요 증감), saving_options(절약 가정) 순으로 쓴다.\n"
        "- 문단 수는 호출 범위 안에서 정보량에 맞게 정한다. "
        "추가 문단은 새로운 근거가 있을 때만 쓴다.\n"
        "- 문단마다 근거 토큰과 필요한 짧은 연결문만 쓴다. "
        "인사·서론·맺음말·제목·표·목록은 생략한다.\n"
        "- 각 문단은 {{근거키}} 하나로 시작한다. 그 뒤 보충은 필요할 때만 짧게 붙인다. "
        "토큰 치환 전 문단은 최대 64자이며 근거 문장을 직접 다시 쓰지 않는다.\n"
        "- 진행 월의 같은 경과 일수 비교와 기록 부족·증감 상쇄를 근거대로 구분한다. "
        "증가 비중은 증가분 합계 기준이다.\n"
        "- 절약은 관측 소비의 독립적인 10%·20% 가정이다. 필수비 감축을 강요하지 않는다. "
        "예산·목표 달성·과소비·최적 감축률·확정 수익을 판단하지 않는다."
    ),
)
REPORT_PROMPT_VERSION = "spending-v1.3"
REPORT_MIN_PARAGRAPHS = 3
REPORT_MAX_PARAGRAPHS = 6
REPORT_REQUIRED_FACTS = ("overview", "driver", "saving_options")


def get_agent_role_prompt() -> str:
    """Return the report SYSTEM prompt used by planning and report generation."""
    return SPEC.get_agent_role_prompt()


@dataclass(frozen=True)
class ReportInputs:
    owner_id: UUID
    month: str
    report: dict[str, Any]
    savings: dict[str, Any]
    observed_at: datetime


async def load_report_inputs(context: ToolContext, month: str) -> ReportInputs:
    """Read the authoritative snapshot before deciding whether inference is needed."""
    owner_id = context.user.id
    observed_at = datetime.now(UTC)
    results = {}
    try:
        await context.session.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )
        for name in SPEC.use_tool:
            results[name] = await use_tool(
                name, {"month": month}, allowed=SPEC.use_tool, context=context
            )
    finally:
        await context.session.rollback()
    return ReportInputs(
        owner_id,
        month,
        results["get_monthly_spending"],
        results["get_category_savings"],
        observed_at,
    )


def report_question(month: str) -> str:
    return (
        f"{month} 소비를 전월과 비교하고 "
        "증감에 가장 영향을 준 카테고리와 10%·20% 감축 시나리오를 설명해 주세요."
    )


async def create_report(
    client: OllamaClient | None,
    context: ToolContext,
    month: str,
    line_count: int | None = None,
    *,
    inputs: ReportInputs | None = None,
) -> dict[str, Any]:
    status = "disabled" if client is None else "generated"
    if client is not None:
        try:
            plan = await select_tools(client, SPEC, {"month": month, "line_count": line_count})
            if [call.name for call in plan.calls] != list(SPEC.use_tool):
                raise ValueError("Both report tools are required in the declared order")
            for call in plan.calls:
                if MonthArguments.model_validate(call.arguments).month != month:
                    raise ValueError("The selected month cannot be changed")
        except (LLMUnavailable, ValueError) as error:
            reason = error.reason if isinstance(error, LLMUnavailable) else "invalid_tool_plan"
            logger.warning("Report fallback stage=planning reason=%s", reason)
            status = "fallback"
    # Tool selections above are validated even when their owner-scoped results were
    # read for the cache check. Reuse that exact snapshot instead of re-reading data.
    if inputs is None:
        inputs = await load_report_inputs(context, month)
    if inputs.month != month:
        raise ValueError("Prepared report inputs must match the selected month")
    report, savings = inputs.report, inputs.savings
    facts = report_facts(report, savings)
    fallback_keys = ["overview", "driver", "saving_options", "detail", "category_focus", "basis"]
    fallback_count = line_count if line_count is not None else 4
    paragraphs = [facts[key] for key in fallback_keys[:fallback_count]]
    if client is not None and status == "generated":
        try:
            paragraphs = await write_grounded(
                client,
                SPEC,
                question=report_question(month),
                facts={key: facts[key] for key in REPORT_FACT_KEYS},
                line_count=line_count,
                required=REPORT_REQUIRED_FACTS,
                min_lines=REPORT_MIN_PARAGRAPHS,
                max_lines=REPORT_MAX_PARAGRAPHS,
                output_schema=ReportText,
            )
            compact = "".join("".join(paragraph.split()) for paragraph in paragraphs)
            if any(term in compact for term in ("예산", "목표", "달성", "과소비")):
                raise LLMUnavailable("unset_budget_claim")
        except LLMUnavailable as error:
            logger.warning("Report fallback stage=writing reason=%s", error.reason)
            status = "fallback"
            paragraphs = [facts[key] for key in fallback_keys[:fallback_count]]
    return {
        "month": month,
        "previous_month": report["previous_month"],
        "comparison_basis": report["comparison_basis"],
        "comparison_days": report["comparison_days"],
        "paragraphs": paragraphs,
        "line_count": len(paragraphs),
        "status": status,
        "model": client.settings.model if client is not None and status == "generated" else None,
        "as_of": inputs.observed_at.isoformat(),
        "source": "본인 마이데이터 소비 집계",
        "category_comparisons": report["category_comparisons"],
        "change_drivers": report["change_drivers"],
        "saving_scenarios": savings["scenarios"],
        "savings_observed_days": savings["observed_days"],
    }
