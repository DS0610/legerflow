"""Versioned, bounded exchange records; Redis contains the temporary transcript."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from agent.chatbot.data.models import QuestionPlan


class Exchange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fingerprint: str = ""
    request_id: UUID
    question: str
    reply: dict[str, object]
    occurred_at: datetime


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    id: UUID
    user_id: UUID
    state: Literal["active", "closing", "archived"] = "active"
    created_at: datetime
    updated_at: datetime
    context: QuestionPlan | None = None
    resumed_from: UUID | None = None
    exchanges: list[Exchange] = Field(default_factory=list)

    def replay(self, request_id: UUID) -> Exchange | None:
        return next((turn for turn in self.exchanges if turn.request_id == request_id), None)
