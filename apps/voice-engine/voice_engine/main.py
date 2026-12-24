"""voice-engine app factory. Run: `uvicorn voice_engine.main:create_app --factory --port 8001`.

- `/ws/plivo`: a Plivo call. The per-call token from the Stream's extraHeaders opens the voice
  session at the api (the call becomes `in_progress`, the agent's config comes back), then the
  Pipecat pipeline runs the conversation (`conversation/session.py`).
- `/ws/browser-test`: the agent console's voice test. A single-use ticket from the api; same
  pipeline, PCM 16 kHz, dry-run tools, nothing stored.
- Shutdown (SIGTERM): stop taking sessions (/ready 503), let live calls finish for up to
  DRAIN_TIMEOUT_S, then make the rest say goodbye, then exit (voice-engine.md section 7).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import sys
import uuid
from collections.abc import AsyncIterator
from importlib.metadata import version
from typing import Any

from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from loguru import logger as pipecat_logger
from pipecat.serializers.plivo import PlivoFrameSerializer

from shared_schemas.health import CheckStatus, DependencyCheck, HealthOut, ReadyOut
from shared_schemas.logging import (
    configure_logging,
    new_request_id,
    reset_request_id,
    set_request_id,
)
from shared_schemas.observability import init_sentry
from voice_engine.api_client import ApiClientError, CallApi, InternalApiClient
from voice_engine.conversation.agent import parse_agent
from voice_engine.conversation.backends import (
    CallSink,
    CallToolBackend,
    NullSink,
    usage_dict,
)
from voice_engine.conversation.providers import ProviderConfigError
from voice_engine.conversation.reporting import Usage
from voice_engine.conversation.session import SessionIO, run_session
from voice_engine.conversation.tools import DryRunBackend
from voice_engine.plivo_stream import read_start
from voice_engine.sessions.registry import CapacityError, SessionRegistry, drain
from voice_engine.settings import VoiceSettings, get_settings
from voice_engine.web_serializer import WEB_SAMPLE_RATE, WebPCMSerializer

log = logging.getLogger(__name__)
VOICE_VERSION = version("vkata-voice-engine")
PIPECAT_VERSION = version("pipecat-ai")

# 1013 "Try Again Later": tells the caller side the endpoint exists but cannot serve yet.
WS_NOT_READY = 1013
WS_POLICY = 1008  # policy violation: no or bad session token / ticket / origin
WS_ERROR = 1011


def create_app(settings: VoiceSettings | None = None) -> FastAPI:  # noqa: PLR0915
    settings = settings or get_settings()
    configure_logging("voice-engine", settings.log_level, json_output=settings.log_json)
    # Pipecat logs through loguru, and at DEBUG it prints the whole LLM context (what the
    # caller said). Our rule is no transcript text in logs: keep it at PIPECAT_LOG_LEVEL.
    pipecat_logger.remove()
    pipecat_logger.add(sys.stderr, level=settings.pipecat_log_level)
    init_sentry(settings, release=VOICE_VERSION)
    registry = SessionRegistry(settings.max_sessions_per_task)
    force_end = asyncio.Event()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if settings.environment not in ("test",):
            _install_drain_on_sigterm(registry, settings, force_end)
        yield

    app = FastAPI(
        title="vkata voice-engine",
        version=VOICE_VERSION,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.registry = registry
    app.state.force_end = force_end

    @app.get("/health", response_model=HealthOut)
    async def health() -> HealthOut:
        return HealthOut(service="voice-engine", version=VOICE_VERSION)

    @app.get("/ready", response_model=ReadyOut, responses={503: {"model": ReadyOut}})
    async def ready(response: Response) -> ReadyOut:
        if registry.draining:
            sessions = DependencyCheck(name="sessions", status="error", detail="draining")
        elif not registry.accepting:
            sessions = DependencyCheck(name="sessions", status="error", detail="at capacity")
        else:
            sessions = DependencyCheck(
                name="sessions", status="ok", detail=f"{registry.active}/{registry.max_sessions}"
            )
        checks = [
            DependencyCheck(name="pipecat", status="ok", detail=PIPECAT_VERSION),
            sessions,
        ]
        status: CheckStatus = "ok" if all(c.status == "ok" for c in checks) else "error"
        if status != "ok":
            response.status_code = 503
        return ReadyOut(status=status, service="voice-engine", checks=checks)

    @app.websocket("/ws/plivo")
    async def ws_plivo(websocket: WebSocket) -> None:
        token = set_request_id(new_request_id())
        try:
            async with registry.session(uuid.uuid4().hex):
                await websocket.accept()
                await _serve_plivo(websocket, settings, force_end)
        except CapacityError as e:
            log.warning("plivo stream refused", extra={"reason": str(e)})
            await websocket.close(code=WS_NOT_READY, reason=str(e))
        except WebSocketDisconnect:
            log.info("plivo stream disconnected")
        finally:
            reset_request_id(token)

    @app.websocket("/ws/browser-test")
    async def ws_browser_test(websocket: WebSocket) -> None:
        token = set_request_id(new_request_id())
        try:
            origin = websocket.headers.get("origin", "")
            ticket = websocket.query_params.get("ticket", "")
            if not settings.browser_test_enabled or origin not in settings.browser_origins:
                log.warning("browser test refused: origin not allowed")
                await websocket.close(code=WS_POLICY, reason="origin not allowed")
                return
            async with registry.session(uuid.uuid4().hex):
                await websocket.accept()
                await _serve_browser_test(websocket, settings, ticket, force_end)
        except CapacityError as e:
            await websocket.close(code=WS_NOT_READY, reason=str(e))
        except WebSocketDisconnect:
            log.info("browser test disconnected")
        finally:
            reset_request_id(token)

    return app


def _install_drain_on_sigterm(
    registry: SessionRegistry, settings: VoiceSettings, force_end: asyncio.Event
) -> None:
    """Replace uvicorn's SIGTERM handling (which would close live WebSockets at once) with a
    drain; when it is done, SIGINT asks uvicorn to stop as usual."""
    loop = asyncio.get_running_loop()

    async def run() -> None:
        log.info("SIGTERM: draining", extra={"active": registry.active})
        ended = await drain(registry, timeout_s=settings.drain_timeout_s, force_end=force_end)
        log.info("drain finished", extra={"all_sessions_ended": ended})
        os.kill(os.getpid(), signal.SIGINT)

    tasks: set[asyncio.Task[None]] = set()

    def handler() -> None:
        if not registry.draining:
            task = loop.create_task(run())
            tasks.add(task)
            task.add_done_callback(tasks.discard)

    try:
        loop.add_signal_handler(signal.SIGTERM, handler)
    except (NotImplementedError, RuntimeError):  # Windows dev loops: keep uvicorn's handler
        log.info("drain on SIGTERM not available on this platform")


async def _serve_plivo(
    websocket: WebSocket, settings: VoiceSettings, force_end: asyncio.Event
) -> None:
    start = await read_start(websocket)
    if start is None or not start.token:
        log.warning("plivo stream without a start event or session token")
        await websocket.close(code=WS_POLICY, reason="no session token")
        return
    api = InternalApiClient(settings)
    try:
        try:
            data = await api.open_voice_session(
                start.token,
                stream_id=start.stream_id or None,
                provider_call_id=start.call_id or None,
            )
        except ApiClientError as e:
            # status None = no answer from the api (timeout or unreachable); else the api said no.
            log.warning("voice session refused", extra={"status": e.status_code, "error": str(e)})
            await websocket.close(code=WS_POLICY, reason="session refused")
            return
        agent = parse_agent(data["agent"])
        call_api = CallApi(api, uuid.UUID(str(data["organization_id"])), uuid.UUID(data["call_id"]))
        log.info(
            "voice session open",
            extra={"call_id": data["call_id"], "org_id": data["organization_id"]},
        )
        sample_rate = start.sample_rate or 8000
        serializer = PlivoFrameSerializer(
            stream_id=start.stream_id,
            call_id=start.call_id or None,
            # No Plivo credentials here: closing the stream ends the call (keepCallAlive),
            # and the api owns every provider API call.
            params=PlivoFrameSerializer.InputParams(
                audio_in_sample_rate=sample_rate,
                audio_out_sample_rate=sample_rate,
                auto_hang_up=False,
            ),
        )

        async def completed(reason: str, usage: Usage, sources: dict[str, str]) -> None:
            await call_api.completed(reason, usage_dict(usage), sources)

        io = SessionIO(
            tools=CallToolBackend(call_api, settings.tool_timeout_s),
            sink=CallSink(call_api),
            on_event=call_api.event,
            on_completed=completed,
        )
        try:
            await run_session(
                websocket,
                agent=agent,
                serializer=serializer,
                sample_rate=sample_rate,
                settings=settings,
                io=io,
                speak_disclosures=not bool(data.get("disclosures_spoken_by_provider")),
                force_end=force_end,
            )
        except ProviderConfigError as e:
            log.error("cannot build the pipeline", extra={"error": str(e)})
            with contextlib.suppress(ApiClientError):
                await call_api.event("error", str(e))
                await call_api.completed("technical", {}, {})
            await websocket.close(code=WS_ERROR, reason="voice pipeline unavailable")
    finally:
        await api.aclose()


async def _serve_browser_test(
    websocket: WebSocket, settings: VoiceSettings, ticket: str, force_end: asyncio.Event
) -> None:
    api = InternalApiClient(settings)
    try:
        try:
            data = await api.claim_test_session(ticket)
        except ApiClientError as e:
            log.warning("browser test ticket refused", extra={"status": e.status_code})
            await websocket.close(code=WS_POLICY, reason="invalid ticket")
            return
        agent = parse_agent(data)

        async def retrieve(query: str, also: str) -> list[dict[str, Any]]:
            return await api.test_retrieve(agent.organization_id, agent.agent_id, query, also)

        async def slots(date: str) -> dict[str, Any]:
            return await api.test_slots(agent.organization_id, date)

        tools = DryRunBackend(retrieve, slots)

        async def no_event(_kind: str, _detail: str = "") -> None:
            return None

        async def completed(reason: str, usage: Usage, sources: dict[str, str]) -> None:
            if data.get("test_id"):
                # Raises when the api is unreachable: the session tries the report again.
                await api.test_usage(
                    agent.organization_id, str(data["test_id"]), usage_dict(usage), sources
                )
            with contextlib.suppress(Exception):
                await websocket.send_json(
                    {
                        "type": "ended",
                        "reason": reason,
                        "usage": usage_dict(usage),
                        "actions": tools.actions,
                    }
                )

        io = SessionIO(
            tools=tools,
            sink=NullSink(),
            on_event=no_event,
            on_completed=completed,
            browser=True,
        )
        log.info("browser test session open", extra={"agent_id": str(agent.agent_id)})
        try:
            await run_session(
                websocket,
                agent=agent,
                serializer=WebPCMSerializer(),
                sample_rate=WEB_SAMPLE_RATE,
                settings=settings,
                io=io,
                speak_disclosures=True,
                force_end=force_end,
            )
        except ProviderConfigError as e:
            with contextlib.suppress(Exception):
                await websocket.send_json({"type": "error", "text": str(e)})
            await websocket.close(code=WS_ERROR, reason="voice pipeline unavailable")
    finally:
        await api.aclose()
