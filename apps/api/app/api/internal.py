"""Internal API for the voice-engine (`/internal/v1`, docs/api-contract.md).

Auth: a short-lived service JWT signed with INTERNAL_SERVICE_SECRET, `aud=vkata:internal`,
`iss=vkata-voice-engine`, carrying the organization it acts for (`org`). The api never trusts the
path alone: it loads the version under that org (RLS), so a token for org A can't read org B.
From Phase 5 the voice-engine opens a call with the per-call session token instead
(`POST /internal/v1/voice-sessions`).

Not for browsers: the path is blocked at the load balancer in AWS (Phase 10), and no CORS.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select

from app.api.deps import EmbedderDep, RedisDep, SessionDep, SettingsDep, TasksDep
from app.common.embeddings import EmbeddingError
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.agents.call_reason import call_reason
from app.modules.agents.models import AgentVersion
from app.modules.agents.personalize import for_incoming, personalize
from app.modules.agents.platform import with_platform_providers
from app.modules.appointments.service import load_org, today_note
from app.modules.billing.service import talk_limit_s
from app.modules.calls.models import Call
from app.modules.calls.state import apply_transition
from app.modules.contacts.models import Contact
from app.modules.knowledge.service import relevant, retrieve
from app.modules.telephony.callbacks import verify_session_token
from app.modules.telephony.processing import START_RECORDING, records_silently, should_record

log = logging.getLogger(__name__)
router = APIRouter(prefix="/internal/v1", tags=["internal"], include_in_schema=False)

AUDIENCE = "vkata:internal"
ISSUER = "vkata-voice-engine"
MAX_TOKEN_LIFETIME_S = 300
CACHE_PREFIX = "agent-config:v1:"
SESSION_PREFIX = "voice-session:v1:"  # call tokens already used
_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> AppError:
    return AppError("invalid_service_token", "Invalid service token", 401)


def verify_service_token(settings: ApiSettings, token: str) -> uuid.UUID:
    """Returns the organization the caller acts for."""
    try:
        claims = jwt.decode(
            token,
            settings.internal_service_secret.get_secret_value(),
            algorithms=["HS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            leeway=10,
            options={"require": ["exp", "iat", "aud", "iss", "org"]},
        )
        if int(claims["exp"]) - int(claims["iat"]) > MAX_TOKEN_LIFETIME_S:
            raise _unauthorized()
        return uuid.UUID(str(claims["org"]))
    except (jwt.PyJWTError, ValueError) as e:
        raise _unauthorized() from e


async def service_org(
    settings: SettingsDep,
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> uuid.UUID:
    if creds is None or creds.scheme.lower() != "bearer":
        raise _unauthorized()
    org_id = verify_service_token(settings, creds.credentials)
    await set_tenant(session, org_id=org_id)
    return org_id


ServiceOrg = Annotated[uuid.UUID, Depends(service_org)]


class AgentRuntimeConfig(BaseModel):
    agent_version_id: uuid.UUID
    agent_id: uuid.UUID
    organization_id: uuid.UUID
    version_no: int
    name: str
    system_prompt: str
    prompt_template_version: str
    config: dict[str, Any]
    about_call: str = ""  # one call's own facts, kept out of the cached system prompt


class RetrieveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    # The caller's own words, searched too; `query` is what the agent made of them in English.
    also: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    k: int = Field(default=4, ge=1, le=8)


class RetrievedOut(BaseModel):
    document_title: str
    content: str
    score: float


class RetrieveResponse(BaseModel):
    items: list[RetrievedOut]


def _version_missing() -> AppError:
    return AppError("version_not_found", "Agent version not found", 404)


async def _cached(redis: Redis, version_id: uuid.UUID) -> AgentRuntimeConfig | None:
    try:
        raw = await redis.get(CACHE_PREFIX + str(version_id))
    except RedisError:
        log.warning("agent config cache read failed")
        return None
    return AgentRuntimeConfig.model_validate_json(raw) if raw else None


async def _load_version(
    session: SessionDep, org_id: uuid.UUID, version_id: uuid.UUID
) -> AgentVersion:
    version = (
        await session.execute(
            select(AgentVersion).where(
                AgentVersion.id == version_id, AgentVersion.organization_id == org_id
            )
        )
    ).scalar_one_or_none()
    if version is None:
        raise _version_missing()
    return version


@router.get("/agent-versions/{version_id}/config", response_model=AgentRuntimeConfig)
async def agent_version_config(
    version_id: uuid.UUID,
    org_id: ServiceOrg,
    session: SessionDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> AgentRuntimeConfig:
    """Everything the voice-engine needs to run a call with this version. Versions are
    immutable, so the cache never goes stale; the TTL only bounds memory."""
    return await runtime_config(session, redis, settings, org_id, version_id)


async def runtime_config(
    session: SessionDep,
    redis: Redis,
    settings: ApiSettings,
    org_id: uuid.UUID,
    version_id: uuid.UUID,
) -> AgentRuntimeConfig:
    cached = await _cached(redis, version_id)
    if cached is not None:
        if cached.organization_id != org_id:
            raise _version_missing()  # same answer as a miss: no cross-tenant existence leak
        return cached
    v = await _load_version(session, org_id, version_id)
    out = AgentRuntimeConfig(
        agent_version_id=v.id,
        agent_id=v.agent_id,
        organization_id=v.organization_id,
        version_no=v.version_no,
        name=v.name,
        system_prompt=v.system_prompt,
        prompt_template_version=v.prompt_template_version,
        config=v.config,
    )
    try:
        await redis.set(
            CACHE_PREFIX + str(version_id),
            json.dumps(out.model_dump(mode="json")),
            ex=settings.agent_config_cache_ttl_s,
        )
    except RedisError:
        log.warning("agent config cache write failed")
    return out


@router.post("/agent-versions/{version_id}/retrieve", response_model=RetrieveResponse)
async def retrieve_knowledge(
    version_id: uuid.UUID,
    body: RetrieveRequest,
    org_id: ServiceOrg,
    session: SessionDep,
    embedder: EmbedderDep,
    settings: SettingsDep,
    request: Request,
) -> RetrieveResponse:
    """The voice-engine's knowledge tool: top-k chunks of the version's agent, org-scoped."""
    v = await _load_version(session, org_id, version_id)
    try:
        hits = await retrieve(
            session,
            embedder,
            organization_id=org_id,
            agent_id=v.agent_id,
            queries=[body.query, body.also],
            k=body.k,
        )
    except EmbeddingError as e:
        raise AppError("embedding_unavailable", str(e), 503) from e
    return RetrieveResponse(
        items=[
            RetrievedOut(document_title=h.document_title, content=h.content, score=h.score)
            for h in relevant(hits, settings.knowledge_min_score)
        ]
    )


# ---------- voice sessions (Phase 5, ADR 0002 #4) ----------


class VoiceSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    stream_id: Annotated[str, StringConstraints(max_length=100)] | None = None
    provider_call_id: Annotated[str, StringConstraints(max_length=100)] | None = None


class VoiceSessionOut(BaseModel):
    call_id: uuid.UUID
    organization_id: uuid.UUID
    agent_version_id: uuid.UUID
    max_call_duration_s: int
    languages: list[str]
    # Phase 6: what the pipeline runs with, and whether the Answer XML already spoke the
    # disclosures (ANSWER_SPEAK_DISCLOSURES), in which case the pipeline skips them.
    agent: AgentRuntimeConfig
    disclosures_spoken_by_provider: bool


async def _use_token(redis: Redis, settings: ApiSettings, body: VoiceSessionRequest) -> bool:
    """A call token opens one voice stream. The same stream may ask again (a repeated request);
    another stream with a used token is a replay. A real new connection has a new token: Plivo
    asks the Answer URL again. Redis down: let the call through, a customer is on the line."""
    key = SESSION_PREFIX + hashlib.sha256(body.token.encode()).hexdigest()
    stream = body.stream_id or f"none:{uuid.uuid4().hex}"
    try:
        if await redis.set(key, stream, nx=True, ex=settings.voice_session_ttl_s + 60):
            return True
        used_by = await redis.get(key)
    except RedisError:
        log.warning("voice token check skipped: redis unavailable")
        return True
    return used_by is None or used_by == stream.encode()


@router.post("/voice-sessions", response_model=VoiceSessionOut)
async def open_voice_session(
    body: VoiceSessionRequest,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    tasks: TasksDep,
) -> VoiceSessionOut:
    """The voice-engine presents the per-call token from the Stream's extraHeaders. The token
    is the credential (minted by the Answer URL, 120 s, one stream, pins org and call); on
    success the call moves to `in_progress` (`source=voice_engine`)."""
    vs = verify_session_token(settings, body.token)
    if vs is None:
        raise AppError("invalid_session_token", "Invalid or expired session token", 401)
    await set_tenant(session, org_id=vs.organization_id)
    call = await session.get(Call, vs.call_id, with_for_update=True)
    if call is None or call.status not in ("answered", "in_progress"):
        raise AppError("call_not_live", "The call is not live", 409)
    if not await _use_token(redis, settings, body):
        log.warning("voice session token used twice", extra={"call_id": str(call.id)})
        raise AppError("session_token_used", "This session token was already used", 409)
    if body.stream_id and not call.stream_id:
        call.stream_id = body.stream_id
    await apply_transition(
        session, call, "in_progress", source="voice_engine", reason="voice stream connected"
    )
    record_now = call.direction == "inbound" and settings.inbound_ring_s > 0
    agent = await runtime_config(
        session, redis, settings, call.organization_id, call.agent_version_id
    )
    # {{name}} and {{any_field}} in the greeting/prompt -> this call's contact (personalize.py).
    contact = await session.get(Contact, call.contact_id) if call.contact_id else None
    system, config = agent.system_prompt, agent.config
    if call.direction == "inbound":  # the caller rang us: incoming greeting, not outgoing
        system, config = for_incoming(system, config)
    system, config = personalize(
        system,
        config,
        contact.name if contact else None,
        contact.custom_fields if contact else None,
    )
    system += today_note(await load_org(session, call.organization_id))
    config = await with_platform_providers(session, config)
    # Little credit left: a shorter call (the agent says goodbye in time).
    max_s = talk_limit_s(call, int(config.get("max_call_duration_s") or 300))
    config = {**config, "max_call_duration_s": max_s}
    about = await call_reason(session, call)
    agent = agent.model_copy(
        update={"system_prompt": system, "config": config, "about_call": about}
    )
    version = await session.get(AgentVersion, call.agent_version_id)
    out = VoiceSessionOut(
        call_id=call.id,
        organization_id=call.organization_id,
        agent_version_id=call.agent_version_id,
        max_call_duration_s=int(agent.config.get("max_call_duration_s") or 300),
        languages=list(version.languages) if version else [],
        agent=agent,
        disclosures_spoken_by_provider=settings.answer_speak_disclosures,
    )
    await session.commit()
    if record_now:
        # An incoming call that rang first was not picked up at answer time, so the recording
        # the Answer URL would start begins now (start_recording is idempotent).
        version_config: dict[str, Any] = dict(version.config) if version else {}
        speak_first = settings.answer_speak_disclosures and should_record(settings, version_config)
        if speak_first or records_silently(settings, version_config):
            tasks.enqueue(START_RECORDING, str(call.organization_id), str(call.id))
    return out
