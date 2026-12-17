"""Expose and dispatch only the tools permitted by each agent."""

from typing import Any

from mcp.contracts import HelpArguments, MonthArguments, QueryArguments
from mcp.resources.context import ToolContext
from mcp.tools.chatbot_tools import query_mydata, search_help
from mcp.tools.report_tools import get_category_savings, get_monthly_spending

TOOLS: dict[str, tuple[str, type[QueryArguments] | type[MonthArguments] | type[HelpArguments]]] = {
    "query_mydata": ("본인 계좌·수입·소비·거래를 조회한다. 월 생략은 전월이다.", QueryArguments),
    "search_help": ("회원가입·로그인·계좌·이체 등 서비스 이용 FAQ를 읽는다.", HelpArguments),
    "get_monthly_spending": (
        "선택 월·전월 소비 증감과 카테고리별 증가·감소 기여도를 읽는다.",
        MonthArguments,
    ),
    "get_category_savings": (
        "관측한 본인 소비를 10%·20% 줄였을 때의 절약액을 계산한다. 예산 설정이 아니다.",
        MonthArguments,
    ),
}


def tool_definitions(allowed: tuple[str, ...]) -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "description": TOOLS[name][0],
            "inputSchema": TOOLS[name][1].model_json_schema(),
        }
        for name in allowed
    ]


async def use_tool(
    name: str, arguments: dict[str, Any], *, allowed: tuple[str, ...], context: ToolContext
) -> dict[str, Any]:
    """The model chooses a function; only the server can authorize and execute it."""
    if name not in allowed or name not in TOOLS:
        raise ValueError("Tool is not available to this agent")
    if name == "query_mydata":
        parsed = QueryArguments.model_validate(arguments)
        if parsed.topic in ("faq", "refusal", "action"):
            raise ValueError("This tool only reads personal facts")
        return await query_mydata(parsed, context)
    if name == "search_help":
        return await search_help(HelpArguments.model_validate(arguments), context)
    month = MonthArguments.model_validate(arguments)
    if name == "get_monthly_spending":
        return await get_monthly_spending(month, context)
    return await get_category_savings(month, context)
