"""챗봇 에이전트가 선택할 수 있는 본인 금융 정보·FAQ 조회 도구."""

from typing import Any

from mcp.contracts import HelpArguments, QueryArguments
from mcp.resources import help as help_resource
from mcp.resources import mydata
from mcp.resources.context import ToolContext


async def query_mydata(arguments: QueryArguments, context: ToolContext) -> dict[str, Any]:
    """인증된 고객의 계좌·수입·소비·거래 조회 리소스를 호출한다."""
    return await mydata.query_mydata(arguments, context)


async def search_help(arguments: HelpArguments, context: ToolContext) -> dict[str, Any]:
    """챗봇 질문에 해당하는 서비스 이용안내 리소스를 호출한다."""
    return await help_resource.search_help(arguments, context)
