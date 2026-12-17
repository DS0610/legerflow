"""Authenticated Redis conversations and PostgreSQL summary history."""

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from agent.chatbot.memory.models import Conversation, Exchange
from agent.chatbot.memory.redis_store import (
    ConversationConflict,
    ConversationLimit,
    ConversationMissing,
    RedisConversations,
)
from agent.chatbot.memory.service import ConversationService
from backend.api.auth.dependencies import NO_STORE, CurrentUser
from backend.api.dependencies import DatabaseSession
from backend.api.integrations.llm import LocalLLM
from backend.api.routes.chatbot import ChatContext, ChatRequest, answer_message
from backend.database.models import ChatSummary
from backend.database.repositories.chat_summaries import find_summary, list_summaries

router = APIRouter(prefix="/chatbot/conversations", tags=["chatbot"])


def unavailable() -> HTTPException:
    return HTTPException(503, "Conversation storage is temporarily unavailable", headers=NO_STORE)


def get_conversations(request: Request) -> RedisConversations:
    store = cast(RedisConversations | None, getattr(request.app.state, "chat_store", None))
    if store is None:
        raise unavailable()
    return store


Store = Annotated[RedisConversations, Depends(get_conversations)]


class StoredChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: UUID
    request_id: UUID
    question: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=400)
    ]
    account_id: UUID | None = None
    resume_id: UUID | None = None


class EndRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: UUID


def public_conversation(conversation: Conversation) -> dict[str, object]:
    return {
        "id": str(conversation.id),
        "resumed_from": str(conversation.resumed_from) if conversation.resumed_from else None,
        "context": asdict(conversation.context) if conversation.context else None,
        "created_at": conversation.created_at.isoformat(),
        "updated_at": conversation.updated_at.isoformat(),
        "exchanges": [
            {
                "request_id": str(turn.request_id),
                "question": turn.question,
                "reply": turn.reply,
                "occurred_at": turn.occurred_at.isoformat(),
            }
            for turn in conversation.exchanges
        ],
    }


def public_summary(summary: ChatSummary) -> dict[str, object]:
    return {
        "id": str(summary.conversation_id),
        "title": summary.title,
        "summary": summary.summary,
        "topics": summary.topics,
        "periods": summary.periods,
        "context": summary.context,
        "turn_count": summary.turn_count,
        "created_at": summary.created_at.isoformat(),
        "ended_at": summary.ended_at.isoformat(),
        "saved_at": summary.saved_at.isoformat()
        if summary.saved_at
        else summary.ended_at.isoformat(),
        "exchanges": summary.exchanges or [],
        "summary_model": summary.summary_model,
    }


@router.get("/current")
async def current(user: CurrentUser, store: Store, response: Response) -> dict[str, object]:
    response.headers.update(NO_STORE)
    try:
        conversation = await ConversationService(store).current(user.id, datetime.now(UTC))
        return {"conversation": public_conversation(conversation) if conversation else None}
    except ConversationConflict:
        raise HTTPException(409, "Conversation changed; refresh", headers=NO_STORE) from None
    except Exception:
        raise unavailable() from None


@router.post("/messages")
async def message(
    payload: StoredChatRequest,
    user: CurrentUser,
    store: Store,
    session: DatabaseSession,
    response: Response,
    llm: LocalLLM,
) -> dict[str, object]:
    response.headers.update(NO_STORE)
    owner_id = user.id
    now = datetime.now(UTC)
    fingerprint = hashlib.sha256(
        json.dumps(
            {
                "question": payload.question,
                "account_id": str(payload.account_id),
                "resume_id": str(payload.resume_id),
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    try:
        service = ConversationService(store)
        conversation, raw = await service.prepare(
            owner_id, payload.conversation_id, now, resumed_from=payload.resume_id
        )
        replay = conversation.replay(payload.request_id)
        if replay:
            if replay.fingerprint != fingerprint:
                raise ConversationConflict
            return {
                **replay.reply,
                "conversation_id": str(conversation.id),
                "request_id": str(replay.request_id),
            }
        if conversation.state != "active":
            raise ConversationConflict
        # Open the snapshot before loading archival context. Financial query handling
        # shares it and never writes to the ledger or the summary table.
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        if not conversation.exchanges:
            if await find_summary(session, owner_id, payload.conversation_id):
                raise ConversationConflict
            if payload.resume_id:
                summary = await find_summary(session, owner_id, payload.resume_id)
                if summary is None:
                    raise ConversationMissing
                conversation.context = (
                    ChatContext.model_validate(summary.context).plan() if summary.context else None
                )
                conversation.resumed_from = payload.resume_id
        elif payload.resume_id != conversation.resumed_from:
            raise ConversationConflict
        context = (
            ChatContext.model_validate(asdict(conversation.context))
            if conversation.context
            else None
        )
        reply = await answer_message(
            ChatRequest(question=payload.question, context=context, account_id=payload.account_id),
            user,
            session,
            response,
            snapshot_started=True,
            llm=llm,
        )
        # FAQ and clarifications may not have queried anything; always release snapshot.
        await session.rollback()
        reply_context = reply.get("context")
        parsed = ChatContext.model_validate(reply_context).plan() if reply_context else None
        updated = await service.append(
            conversation,
            raw,
            Exchange(
                request_id=payload.request_id,
                fingerprint=fingerprint,
                question=payload.question,
                reply=reply,
                occurred_at=now,
            ),
            datetime.now(UTC),
            parsed if reply.get("kind") == "data" else None,
        )
        stored = updated.replay(payload.request_id)
        assert stored is not None
        return {
            **stored.reply,
            "conversation_id": str(updated.id),
            "request_id": str(payload.request_id),
        }
    except ConversationMissing:
        await session.rollback()
        raise HTTPException(404, "Conversation not found", headers=NO_STORE) from None
    except ConversationConflict:
        await session.rollback()
        raise HTTPException(409, "Conversation changed; refresh", headers=NO_STORE) from None
    except ConversationLimit:
        await session.rollback()
        raise HTTPException(413, "Start a new conversation", headers=NO_STORE) from None
    except HTTPException:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise unavailable() from None


@router.post("/end")
async def end(
    payload: EndRequest, user: CurrentUser, store: Store, response: Response, request: Request
) -> dict[str, bool]:
    response.headers.update(NO_STORE)
    try:
        await ConversationService(store).end(user.id, payload.conversation_id, datetime.now(UTC))
        wake = getattr(request.app.state, "chat_archive_wake", None)
        if wake is not None:
            wake.set()
        return {"summary_pending": True}
    except ConversationMissing:
        raise HTTPException(404, "Conversation not found", headers=NO_STORE) from None
    except ConversationConflict:
        raise HTTPException(409, "Conversation changed; refresh", headers=NO_STORE) from None
    except Exception:
        raise unavailable() from None


@router.get("/summaries")
async def summaries(
    user: CurrentUser,
    session: DatabaseSession,
    response: Response,
    before: datetime | None = None,
    before_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=10)] = 10,
) -> dict[str, object]:
    response.headers.update(NO_STORE)
    if (before is None) != (before_id is None) or (before and before.tzinfo is None):
        raise HTTPException(422, "Invalid history cursor", headers=NO_STORE)
    try:
        rows = await list_summaries(
            session, user.id, before=before, before_id=before_id, limit=limit
        )
        return {
            "items": [
                {
                    "id": str(row.conversation_id),
                    "title": row.title,
                    "ended_at": row.ended_at.isoformat(),
                    "saved_at": row.saved_at.isoformat()
                    if row.saved_at
                    else row.ended_at.isoformat(),
                }
                for row in rows
            ],
            "next_cursor": None,
        }
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None


@router.get("/summaries/{conversation_id}")
async def summary_detail(
    conversation_id: UUID, user: CurrentUser, session: DatabaseSession, response: Response
) -> dict[str, object]:
    response.headers.update(NO_STORE)
    try:
        summary = await find_summary(session, user.id, conversation_id)
        if summary is None:
            raise HTTPException(404, "Conversation not found", headers=NO_STORE)
        return public_summary(summary)
    except SQLAlchemyError, OSError, TimeoutError:
        raise unavailable() from None
