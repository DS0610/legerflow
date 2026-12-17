"""Authenticated personal-data chat with a transaction that cannot modify financial data."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from agent.chatbot.agent import respond
from agent.chatbot.data.faq import answer_faq
from agent.chatbot.data.models import DataAnswer, QuestionPlan, Topic
from agent.chatbot.data.planner import plan_question
from agent.chatbot.data.responder import render_answer
from backend.api.auth.dependencies import NO_STORE, CurrentUser
from backend.api.dependencies import DatabaseSession
from backend.api.integrations.llm import LocalLLM, OllamaClient
from backend.database.repositories.chatbot import ChatbotAccountNotFound, load_personal_facts
from mcp.tools import ToolContext

router = APIRouter(prefix="/chatbot", tags=["chatbot"])
Text40 = Annotated[str, StringConstraints(strict=True, max_length=40)]
Text80 = Annotated[str, StringConstraints(strict=True, max_length=80)]
Money = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]{0,19})$")]


class ChatContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Topic
    month: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}$")]
    category: Text40 | None = None
    merchant: Text80 | None = None
    day: Annotated[int | None, Field(ge=1, le=31)] = None
    direction: Literal["all", "in", "out"] = "all"
    minimum: Money | None = None
    maximum: Money | None = None
    limit: Annotated[int, Field(ge=1, le=20)] = 10
    account_id: UUID | None = None

    def plan(self) -> QuestionPlan:
        return QuestionPlan(
            self.topic,
            self.month,
            self.category,
            self.merchant,
            self.day,
            self.direction,
            self.minimum,
            self.maximum,
            self.limit,
            str(self.account_id) if self.account_id else None,
        )


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=400)
    ]
    context: ChatContext | None = None
    account_id: UUID | None = None


@router.post("/messages")
async def chat(
    payload: ChatRequest,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    llm: LocalLLM,
) -> dict[str, object]:
    return await answer_message(payload, user, session, response, llm=llm)


async def answer_message(
    payload: ChatRequest,
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    *,
    snapshot_started: bool = False,
    llm: OllamaClient | None = None,
) -> dict[str, object]:
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    try:
        plan = plan_question(
            payload.question,
            now.date(),
            context=payload.context.plan() if payload.context else None,
        )
    except ValueError as error:
        response.headers.update(NO_STORE)
        return {
            "kind": "notice",
            "paragraphs": [str(error)],
            "link": {"to": "/my-data", "label": "조회 월과 기록 확인"},
            "source": "질문 범위 확인",
            "as_of": now.isoformat(),
            "context": None,
        }
    try:
        if llm is not None:
            result = await respond(
                llm,
                ToolContext(
                    session=session,
                    user=user,
                    today=now.date(),
                    question=payload.question,
                    account_id=payload.account_id,
                    previous_account_id=plan.account_id,
                ),
                plan,
                payload.context.plan() if payload.context else None,
                snapshot_started=snapshot_started,
            )
            response.headers.update(NO_STORE)
            return result
        if plan.topic in ("faq", "refusal", "action"):
            answer = render_answer(plan, None, as_of=now.isoformat())
        else:
            # Authentication has already committed its session heartbeat. All facts now
            # come from one read-only snapshot; no account/ledger mutation can run here.
            if not snapshot_started:
                await session.execute(
                    text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                )
            plan, facts = await load_personal_facts(
                session, user, plan, payload.question, now.date(), payload.account_id
            )
            answer = render_answer(plan, facts, as_of=now.isoformat())
            await session.rollback()
    except ChatbotAccountNotFound:
        await session.rollback()
        raise HTTPException(404, "Account not found", headers=NO_STORE) from None
    except ValueError as error:
        await session.rollback()
        answer = DataAnswer(
            "notice",
            [str(error)],
            {"to": "/accounts", "label": "내 계좌 확인"},
            plan.month,
            plan.topic,
            plan.category,
            plan.merchant,
            "질문 범위 확인",
            now.isoformat(),
        )
    except SQLAlchemyError, OSError, TimeoutError:
        await session.rollback()
        raise HTTPException(503, "Chat data is temporarily unavailable", headers=NO_STORE) from None
    if plan.topic == "faq":
        paragraphs, link = answer_faq(payload.question)
        answer = DataAnswer(
            "faq",
            paragraphs,
            link,
            plan.month,
            plan.topic,
            None,
            None,
            "이용안내 FAQ",
            now.isoformat(),
        )
    response.headers.update(NO_STORE)
    return {**asdict(answer), "context": asdict(plan)}
