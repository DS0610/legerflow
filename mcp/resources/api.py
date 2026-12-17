"""Typed HTTP access to the same read-only resources used by agent tools."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.api.auth.dependencies import NO_STORE, CurrentUser
from backend.api.dependencies import DatabaseSession
from backend.database.repositories.chatbot import ChatbotAccountNotFound
from mcp.contracts import HelpArguments, MonthArguments, QueryArguments
from mcp.resources import help as help_resource
from mcp.resources import mydata
from mcp.resources.context import ToolContext

router = APIRouter(prefix="/mcp/resources", tags=["agent-resources"])


async def read_resource[Arguments: BaseModel](
    function: Callable[[Arguments, ToolContext], Awaitable[dict[str, Any]]],
    payload: Arguments,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    *,
    question: str = "",
) -> dict[str, Any]:
    response.headers.update(NO_STORE)
    try:
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        return await function(
            payload,
            ToolContext(session, user, datetime.now(ZoneInfo("Asia/Seoul")).date(), question),
        )
    except ChatbotAccountNotFound:
        raise HTTPException(404, "Account not found", headers=NO_STORE) from None
    except ValueError:
        raise HTTPException(422, "Invalid resource query", headers=NO_STORE) from None
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            503, "Resource data is temporarily unavailable", headers=NO_STORE
        ) from None
    finally:
        await session.rollback()


@router.post(
    "/query_mydata",
    summary="본인 계좌·수입·소비·거래 조회",
    operation_id="query_mydata",
    response_model=dict[str, Any],
)
async def api_query_mydata(
    payload: QueryArguments, user: CurrentUser, session: DatabaseSession, response: Response
) -> dict[str, Any]:
    """도구 입력을 검증하고 로그인한 사용자의 금융 기록만 조회한다."""
    if payload.topic in ("faq", "action", "refusal"):
        raise HTTPException(422, "A financial query topic is required", headers=NO_STORE)
    return await read_resource(mydata.query_mydata, payload, user, session, response)


@router.post(
    "/get_monthly_spending",
    summary="선택 월·전월 소비 및 일별·분류별 수치 조회",
    operation_id="get_monthly_spending",
    response_model=dict[str, Any],
)
async def api_get_monthly_spending(
    payload: MonthArguments, user: CurrentUser, session: DatabaseSession, response: Response
) -> dict[str, Any]:
    """본인 소비 원장을 읽어 마이데이터 그래프와 같은 기준으로 집계한다."""
    return await read_resource(mydata.get_monthly_spending, payload, user, session, response)


@router.post(
    "/get_category_savings",
    summary="본인 소비 카테고리별 절약 시나리오 조회",
    operation_id="get_category_savings",
    response_model=dict[str, Any],
)
async def api_get_category_savings(
    payload: MonthArguments, user: CurrentUser, session: DatabaseSession, response: Response
) -> dict[str, Any]:
    """실제 소비를 읽어 감축 비율별 절약액과 줄인 뒤 소비를 정수 원으로 계산한다."""
    return await read_resource(mydata.get_category_savings, payload, user, session, response)


class HelpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


@router.post(
    "/search_help",
    summary="서비스 이용안내 조회",
    operation_id="search_help",
    response_model=dict[str, Any],
)
async def api_search_help(
    payload: HelpRequest, user: CurrentUser, session: DatabaseSession, response: Response
) -> dict[str, Any]:
    """현재 프로젝트의 FAQ에서 질문에 맞는 이용안내를 가져온다."""
    return await read_resource(
        help_resource.search_help,
        HelpArguments(),
        user,
        session,
        response,
        question=payload.question,
    )
