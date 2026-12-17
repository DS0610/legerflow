"""Authenticated local user information."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict

from backend.api.auth.dependencies import CurrentUser

router = APIRouter(prefix="/users", tags=["users"])


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str | None
    role: str
    status: str
    created_at: datetime


@router.get("/me", response_model=UserResponse)
async def get_me(response: Response, user: CurrentUser) -> UserResponse:
    response.headers["Cache-Control"] = "no-store"
    return UserResponse.model_validate(user)
