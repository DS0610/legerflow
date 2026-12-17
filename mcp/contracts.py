"""Strict tool arguments. Identity and SQL can never be supplied by a model."""

import calendar
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from agent.chatbot.data.models import QuestionPlan, Topic
from agent.chatbot.data.planner import validate_month

Money = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]{0,19})$")]


class QueryArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    topic: Topic
    month: str
    category: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    merchant: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    day: Annotated[int, Field(ge=1, le=31)] | None = None
    direction: Literal["all", "in", "out"] = "all"
    minimum: Money | None = None
    maximum: Money | None = None
    limit: Annotated[int, Field(ge=1, le=20)] = 10

    @model_validator(mode="after")
    def valid_filters(self) -> Self:
        validate_month(self.month)
        if self.day and self.day > calendar.monthrange(*map(int, self.month.split("-")))[1]:
            raise ValueError("Invalid calendar day")
        if self.minimum is not None and self.maximum is not None:
            if int(self.minimum) > int(self.maximum):
                raise ValueError("Invalid amount range")
        if (self.minimum is not None or self.maximum is not None) and self.topic != "transactions":
            raise ValueError("Amount filters require transaction search")
        if self.day and self.topic in ("summary", "monthly", "comparison"):
            raise ValueError("This topic requires a whole month")
        if (self.category or self.merchant) and self.topic in ("income", "funding", "net_income"):
            raise ValueError("This topic does not support expense filters")
        return self

    def plan(self, account_id: str | None = None) -> QuestionPlan:
        return QuestionPlan(**self.model_dump(), account_id=account_id)


class MonthArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    month: str

    @model_validator(mode="after")
    def valid_month(self) -> Self:
        validate_month(self.month)
        return self


class HelpArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    arguments: dict[str, Any]


class ToolPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calls: list[ToolCall] = Field(min_length=1, max_length=2)
