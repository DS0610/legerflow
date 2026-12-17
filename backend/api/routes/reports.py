"""Generate an owner-scoped report separately from dashboard data loading."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import SQLAlchemyError

from backend.api.application.reports import ReportInProgress, get_or_create_report, public_report
from backend.api.auth.dependencies import NO_STORE, CurrentUser
from backend.api.dependencies import DatabaseSession
from backend.api.integrations.llm import LocalLLM
from backend.api.routes.ledger import month_bounds
from backend.database.repositories.spending_reports import ReportRepository
from mcp.tools import ToolContext

router = APIRouter(tags=["my-data"])


def get_report_repository(session: DatabaseSession) -> ReportRepository:
    return ReportRepository(session)


ReportStorage = Annotated[ReportRepository, Depends(get_report_repository)]


async def serve_report(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    llm: LocalLLM,
    storage: ReportRepository,
    month: str | None,
    lines: int | None,
    *,
    force: bool = False,
) -> dict[str, Any] | JSONResponse:
    selected, _, _ = month_bounds(month)
    response.headers.update(NO_STORE)
    try:
        return await get_or_create_report(
            llm,
            ToolContext(session, user, datetime.now(ZoneInfo("Asia/Seoul")).date()),
            storage,
            selected,
            lines,
            force=force,
        )
    except ReportInProgress as pending:
        return JSONResponse(
            {
                "status": "pending",
                "month": selected,
                "retry_after": 2,
                "previous_report_id": str(pending.previous_id) if pending.previous_id else None,
            },
            status_code=202,
            headers={**NO_STORE, "Retry-After": "2"},
        )
    except SQLAlchemyError, OSError, TimeoutError:
        await session.rollback()
        raise HTTPException(
            503, "Report data is temporarily unavailable", headers=NO_STORE
        ) from None


@router.get("/my-data/report", response_model=None)
async def monthly_report(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    llm: LocalLLM,
    storage: ReportStorage,
    month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")] = None,
    lines: Annotated[int | None, Query(ge=3, le=6)] = None,
) -> dict[str, Any] | JSONResponse:
    return await serve_report(user, session, response, llm, storage, month, lines)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.post("/my-data/report/refresh", response_model=None)
async def refresh_report(
    payload: RefreshRequest,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    llm: LocalLLM,
    storage: ReportStorage,
    month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")] = None,
) -> dict[str, Any] | JSONResponse:
    return await serve_report(user, session, response, llm, storage, month, None, force=True)


@router.get("/my-data/reports")
async def report_history(
    user: CurrentUser,
    response: Response,
    storage: ReportStorage,
    month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> dict[str, Any]:
    if month is not None:
        month_bounds(month)
    response.headers.update(NO_STORE)
    try:
        return {"items": await storage.history(user.id, month, limit)}
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            503, "Report history is temporarily unavailable", headers=NO_STORE
        ) from None


@router.get("/my-data/reports/{report_id}")
async def saved_report(
    report_id: UUID,
    user: CurrentUser,
    response: Response,
    storage: ReportStorage,
) -> dict[str, Any]:
    response.headers.update(NO_STORE)
    try:
        record = await storage.find_id(user.id, report_id)
        if record is None:
            raise HTTPException(404, "Report not found", headers=NO_STORE)
        return public_report(record, "historical")
    except SQLAlchemyError, OSError, TimeoutError:
        raise HTTPException(
            503, "Report history is temporarily unavailable", headers=NO_STORE
        ) from None
