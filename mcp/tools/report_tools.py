"""마이데이터 리포트 에이전트가 선택할 수 있는 소비 조회 도구."""

from typing import Any

from mcp.contracts import MonthArguments
from mcp.resources import mydata
from mcp.resources.context import ToolContext


async def get_monthly_spending(arguments: MonthArguments, context: ToolContext) -> dict[str, Any]:
    """본인의 전월 대비 증감과 증가·감소에 기여한 카테고리를 조회한다."""
    return await mydata.get_monthly_spending(arguments, context)


async def get_category_savings(arguments: MonthArguments, context: ToolContext) -> dict[str, Any]:
    """실제 관측 소비의 10%·20% 감축 시나리오를 가져온다."""
    return await mydata.get_category_savings(arguments, context)
