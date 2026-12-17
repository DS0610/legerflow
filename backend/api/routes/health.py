"""Process liveness; intentionally independent of the database."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from backend.api.dependencies import get_database
from backend.database.session import Database

router = APIRouter(prefix="/health", tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/live", response_model=LivenessResponse)
async def get_liveness(response: Response) -> LivenessResponse:
    """Confirm that the API process can handle requests, without checking dependencies."""
    response.headers["Cache-Control"] = "no-store"
    return LivenessResponse()


class ReadinessResponse(BaseModel):
    status: Literal["ok", "unavailable"]


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse, "description": "Database unavailable"}},
)
async def get_readiness(
    response: Response,
    database: Annotated[Database, Depends(get_database)],
) -> ReadinessResponse:
    """Check the database without exposing connection details or driver errors."""
    response.headers["Cache-Control"] = "no-store"
    try:
        await database.check_connection()
    except SQLAlchemyError, OSError, TimeoutError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="unavailable")
    return ReadinessResponse(status="ok")
