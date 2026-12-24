"""api app factory. Run: `uvicorn app.main:create_app --factory`."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from app.api import internal, internal_calls, ops
from app.api.v1.router import api_v1
from app.common.email import create_email_sender
from app.common.embeddings import create_embedder
from app.common.llm import create_chat_model
from app.common.storage import ObjectStorage
from app.common.tasks import create_task_queue
from app.core.errors import CrashMiddleware, install_error_handlers
from app.core.firebase import FirebaseVerifier
from app.core.privacy import protect
from app.core.settings import ApiSettings, get_settings
from app.database.session import create_engine, create_sessionmaker
from app.middleware.limits import BodyLimitMiddleware
from app.middleware.request_id import RequestIdMiddleware
from app.modules.agent_builder.llm import AnthropicBuilder
from app.modules.appointments.booking_page import public as booking_public
from app.modules.assistant.llm import AnthropicAssistant
from app.modules.campaigns import live
from app.modules.inbound.router import connect as inbound_connect
from app.modules.instant.router import public as instant_public
from app.modules.knowledge.models import EMBEDDING_DIM
from app.modules.knowledge.service import NoScanner
from shared_schemas.logging import configure_logging
from shared_schemas.observability import init_sentry

log = logging.getLogger(__name__)


async def _sync_inbound(app: FastAPI, settings: ApiSettings) -> None:
    try:
        async with app.state.sessionmaker() as s:
            await inbound_connect(s, settings, app.state.redis)
    except Exception:
        log.exception("incoming-call numbers were not connected at start-up")


def _warn_shared_address(settings: ApiSettings) -> None:
    if settings.environment in ("staging", "production") and not settings.forwarded_allow_ips:
        log.warning(
            "FORWARDED_ALLOW_IPS is not set: behind a load balancer every visitor looks like one "
            "address, so they share the login and lead-page rate limits"
        )


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging("api", settings.log_level, json_output=settings.log_json)
    live.configure(settings.redis_url)  # Phase 8: live campaign publisher
    init_sentry(settings, release=ops.API_VERSION)
    protect()  # no phone numbers or emails in logs and error reports
    _warn_shared_address(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        app.state.engine = engine
        app.state.sessionmaker = create_sessionmaker(engine)
        app.state.redis = Redis.from_url(
            settings.redis_url, socket_timeout=settings.ready_timeout_s
        )
        app.state.http = httpx.AsyncClient(timeout=settings.ready_timeout_s)
        log.info("api started", extra={"environment": settings.environment})
        # Incoming calls: point the answering numbers at this api's public address (it
        # changes with every local tunnel). In the background: start-up never waits on Plivo.
        sync = (
            asyncio.create_task(_sync_inbound(app, settings))
            if settings.telephony_provider == "plivo" and settings.public_api_url
            else None
        )
        try:
            yield
        finally:
            if sync is not None and not sync.done():
                sync.cancel()
            await app.state.http.aclose()
            if getattr(app.state, "outbound_http", None) is not None:
                await app.state.outbound_http.aclose()
            await app.state.redis.aclose()
            await engine.dispose()

    live_site = settings.environment == "production"
    app = FastAPI(
        title="vkata API",
        version=ops.API_VERSION,
        # The API's description is for developers, not for the internet.
        docs_url=None if live_site else "/api/v1/docs",
        openapi_url=None if live_site else "/api/v1/openapi.json",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.email_sender = create_email_sender(settings)
    app.state.firebase = (
        FirebaseVerifier(settings.firebase_project_id) if settings.firebase_project_id else None
    )
    # Clients are created lazily by their libraries: no network calls at startup.
    app.state.storage = ObjectStorage.from_settings(settings)
    app.state.embedder = create_embedder(settings, EMBEDDING_DIM)
    app.state.chat_model = create_chat_model(settings)
    app.state.agent_builder = AnthropicBuilder(settings)
    app.state.assistant = AnthropicAssistant(settings)
    app.state.task_queue = create_task_queue(settings)
    app.state.file_scanner = NoScanner()

    app.add_middleware(CrashMiddleware)
    # Inside CORS, so a refused upload still reaches the web app as a readable error.
    app.add_middleware(BodyLimitMiddleware, settings=settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,  # the refresh-token cookie
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Org-Id",
            "Idempotency-Key",
            settings.request_id_header,
        ],
        expose_headers=[settings.request_id_header],
    )
    # Added last = outermost: every response, including CORS and errors, carries the ID.
    app.add_middleware(RequestIdMiddleware, header_name=settings.request_id_header)
    install_error_handlers(app)

    app.include_router(ops.router)
    app.include_router(api_v1)
    app.include_router(booking_public)  # /book/{key} customers book a free time
    app.include_router(instant_public)  # /p/{slug} lead pages and /api/v1/leads/{key}
    app.include_router(internal.router)
    app.include_router(internal_calls.router)
    return app
