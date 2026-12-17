"""ASGI application factory and Uvicorn entry point."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from agent.chatbot.memory.config import ChatMemorySettings
from agent.chatbot.memory.redis_store import RedisConversations
from agent.chatbot.memory.worker import run_worker
from backend.api.auth.config import JWTSettings
from backend.api.auth.service import AuthService
from backend.api.core.config import Settings
from backend.api.integrations.llm import LLMSettings, OllamaClient
from backend.api.routes.accounts import router as accounts_router
from backend.api.routes.auth import router as auth_router
from backend.api.routes.chat_conversations import router as conversations_router
from backend.api.routes.chatbot import router as chatbot_router
from backend.api.routes.health import router as health_router
from backend.api.routes.ledger import router as ledger_router
from backend.api.routes.reports import router as reports_router
from backend.api.routes.transfers import router as transfers_router
from backend.api.routes.users import router as users_router
from backend.database.config import DatabaseSettings
from backend.database.session import Database
from mcp.resources.api import router as resources_router


def create_app(
    settings: Settings | None = None,
    database_settings: DatabaseSettings | None = None,
    jwt_settings: JWTSettings | None = None,
    llm_settings: LLMSettings | None = None,
) -> FastAPI:
    """Build an application with validated, injectable configuration."""
    config = settings if settings is not None else Settings()
    enable_docs = config.environment == "development"

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        # Creating the engine is lazy: a DB outage must not break process liveness.
        db_config = database_settings if database_settings is not None else DatabaseSettings()
        auth_config = jwt_settings if jwt_settings is not None else JWTSettings()
        application.state.jwt_settings = auth_config
        database = Database(db_config)
        application.state.database = database
        store = None
        worker = None
        model_config = llm_settings if llm_settings is not None else LLMSettings()
        llm = OllamaClient(model_config) if model_config.enabled else None
        application.state.llm = llm
        try:
            store = RedisConversations.connect(ChatMemorySettings())
            application.state.chat_store = store
            wake = asyncio.Event()
            application.state.chat_archive_wake = wake
            worker = asyncio.create_task(run_worker(store, database, llm=llm, wake=wake))
        except ImportError:
            logging.getLogger(__name__).warning(
                "Chat Redis driver unavailable; install requirements"
            )
        try:
            application.state.auth_service = (
                AuthService(auth_config) if auth_config.secret_key is not None else None
            )
            yield
        finally:
            if worker is not None:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
            if store is not None:
                await store.connection.aclose()
            if llm is not None:
                await llm.close()
            await database.dispose()

    application = FastAPI(
        title=config.name,
        version="0.1.0",
        docs_url="/docs" if enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if enable_docs else None,
        lifespan=lifespan,
    )
    application.state.settings = config
    application.state.chat_store = None
    application.state.llm = None
    application.state.chat_archive_wake = None

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        # Rejected inputs must not echo plaintext passwords in validation responses.
        details = [
            {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
            for item in error.errors()
        ]
        return JSONResponse(
            status_code=422, content={"detail": details}, headers={"Cache-Control": "no-store"}
        )

    application.include_router(accounts_router, prefix="/api/v1")
    application.include_router(ledger_router, prefix="/api/v1")
    application.include_router(reports_router, prefix="/api/v1")
    application.include_router(resources_router, prefix="/api/v1")
    application.include_router(transfers_router, prefix="/api/v1")
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(chatbot_router, prefix="/api/v1")
    application.include_router(conversations_router, prefix="/api/v1")
    application.include_router(health_router, prefix="/api/v1")
    application.include_router(users_router, prefix="/api/v1")
    return application


app = create_app()
