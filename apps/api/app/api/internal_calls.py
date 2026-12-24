"""Call-scoped internal API for the voice-engine (Phase 6, docs/api-contract.md "Internal
endpoints", ADR 0008).

Auth: the service JWT of `internal.py` (`aud=vkata:internal`, `org` claim) **plus** a `call`
claim that must equal the call in the path. The voice-engine learns both from
`POST /internal/v1/voice-sessions` (which checked the per-call session token), so a bug there
can't write into another call, and RLS (org from the token) keeps it inside the tenant.

Writes are idempotent: the engine retries a batch after a timeout, and natural keys
(call+seq, call+turn, call+metric) make a repeat a no-op.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import jwt
from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import EmbedderDep, RedisDep, SessionDep, SettingsDep, TasksDep, TelephonyDep
from app.api.internal import (
    AUDIENCE,
    ISSUER,
    MAX_TOKEN_LIFETIME_S,
    RetrievedOut,
    RetrieveRequest,
    RetrieveResponse,
    verify_service_token,
)
from app.common.embeddings import EmbeddingError
from app.core.errors import AppError
from app.database.tenant import set_tenant
from app.modules.agents.models import Agent, AgentVersion
from app.modules.agents.voice_test import TEST_TICKET_PREFIX
from app.modules.analysis.models import CallAnalysis
from app.modules.analysis.service import requeue
from app.modules.appointments import service as calendar
from app.modules.billing import service as billing
from app.modules.calls.costs import UsageItem
from app.modules.calls.models import Call
from app.modules.calls.state import TERMINAL
from app.modules.campaigns.dispatcher import pause_for_voice_outage, requeue_after_outage
from app.modules.contacts.models import Contact, Suppression
from app.modules.contacts.service import record_opt_out
from app.modules.conversations.models import (
    FollowUpTask,
    TranscriptSegment,
    TurnMetric,
    UsageRecord,
)
from app.modules.integrations.events import emit
from app.modules.knowledge.service import relevant, retrieve
from app.modules.platform_admin.alarms import note_problem
from app.modules.telephony.base import ProviderError
from app.modules.telephony.callbacks import callback_url
from app.modules.telephony.processing import START_RECORDING, should_record

log = logging.getLogger(__name__)
router = APIRouter(prefix="/internal/v1", tags=["internal"], include_in_schema=False)
_bearer = HTTPBearer(auto_error=False)
LIVE = ("answered", "in_progress")
CUT_SHORT = {
    "shutdown": "The call was cut short by a restart on our side. Please call them back.",
    "technical": "The call was cut short by a technical problem. Please call them back.",
}
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")

EndReason = Literal[
    "completed",
    "not_interested",
    "opt_out",
    "callback_requested",
    "wrong_number",
    "transferred",
    "silence",
    "max_duration",
    "technical",
    "vendor_credits",  # a voice vendor account (Sarvam) has no credits left
    "caller_hung_up",
    "shutdown",
    "other",
]


def _unauthorized() -> AppError:
    return AppError("invalid_service_token", "Invalid service token", 401)


async def call_scope(
    call_id: uuid.UUID,
    settings: SettingsDep,
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Call:
    if creds is None or creds.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        claims = jwt.decode(
            creds.credentials,
            settings.internal_service_secret.get_secret_value(),
            algorithms=["HS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            leeway=10,
            options={"require": ["exp", "iat", "aud", "iss", "org", "call"]},
        )
        if int(claims["exp"]) - int(claims["iat"]) > MAX_TOKEN_LIFETIME_S:
            raise _unauthorized()
        org_id = uuid.UUID(str(claims["org"]))
        token_call = uuid.UUID(str(claims["call"]))
    except (jwt.PyJWTError, ValueError) as e:
        raise _unauthorized() from e
    if token_call != call_id:
        raise _unauthorized()
    await set_tenant(session, org_id=org_id)
    call = await session.get(Call, call_id)
    if call is None:
        raise AppError("call_not_found", "Call not found", 404)
    return call


CallScope = Annotated[Call, Depends(call_scope)]


class Ok(BaseModel):
    ok: bool = True
    stored: int = 0


# ---------- events ----------


class CallEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["disclosures_spoken", "error", "vendor_problem"]
    detail: Annotated[str, StringConstraints(max_length=300)] = ""


@router.post("/calls/{call_id}/events", response_model=Ok)
async def call_event(  # noqa: PLR0917  (FastAPI dependencies)
    body: CallEventIn,
    call: CallScope,
    session: SessionDep,
    settings: SettingsDep,
    tasks: TasksDep,
    redis: RedisDep,
) -> Ok:
    if body.type == "vendor_problem":  # detail: "sarvam:credits"
        vendor, _, problem = body.detail.partition(":")
        await note_problem(redis, vendor, problem)
        return Ok()
    if body.type == "error":
        log.warning(
            "voice-engine reported an error",
            extra={"call_id": str(call.id), "detail": body.detail},
        )
        return Ok()
    # The pipeline has spoken the recording disclosure: only now may recording start.
    version = await session.get(AgentVersion, call.agent_version_id)
    config: dict[str, Any] = dict(version.config) if version else {}
    if (
        not settings.answer_speak_disclosures
        and call.status in LIVE
        and should_record(settings, config)
    ):
        tasks.enqueue(START_RECORDING, str(call.organization_id), str(call.id))
    return Ok()


# ---------- transcript, metrics, usage ----------


async def _erased(session: SessionDep, call: Call) -> bool:
    """The person was erased while this call was live: what is said on it is not kept."""
    contact = await session.get(Contact, call.contact_id) if call.contact_id else None
    if contact is not None:
        return contact.status == "erased"
    return call.direction == "outbound" and call.to_e164 is None


class SegmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seq: int = Field(ge=0, le=100_000)
    speaker: Literal["caller", "agent"]
    text: Annotated[str, StringConstraints(max_length=4000)]
    language: Annotated[str, StringConstraints(max_length=10)] | None = None
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    interrupted: bool = False


class SegmentsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    segments: list[SegmentIn] = Field(max_length=200)


@router.post("/calls/{call_id}/transcript-segments", response_model=Ok)
async def transcript_segments(
    body: SegmentsIn, call: CallScope, session: SessionDep, settings: SettingsDep
) -> Ok:
    if not body.segments:
        return Ok()
    erased = await _erased(session, call)
    rows = [
        {"id": uuid.uuid4(), "organization_id": call.organization_id, "call_id": call.id}
        | seg.model_dump()
        | ({"text": "[erased]"} if erased else {})
        for seg in body.segments
    ]
    result = await session.execute(
        insert(TranscriptSegment)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["call_id", "seq"])
        .returning(TranscriptSegment.id)
    )
    stored = len(result.all())
    if (
        stored
        and call.status in TERMINAL
        and await session.scalar(select(CallAnalysis.id).where(CallAnalysis.call_id == call.id))
    ):
        # The last lines arrived after the call was analysed (the voice-engine retried its
        # report): analyse again, or the summary would miss how the call ended.
        await requeue(session, call, settings)
    await session.commit()
    return Ok(stored=stored)


class TurnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turn_no: int = Field(ge=0, le=10_000)
    vad_stop_ms: int | None = Field(default=None, ge=0)
    stt_final_ms: int | None = Field(default=None, ge=0)
    turn_detect_ms: int | None = Field(default=None, ge=0)
    llm_first_token_ms: int | None = Field(default=None, ge=0)
    tts_first_byte_ms: int | None = Field(default=None, ge=0)
    total_ms: int = Field(ge=0)


class TurnsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turns: list[TurnIn] = Field(max_length=200)


@router.post("/calls/{call_id}/turn-metrics", response_model=Ok)
async def turn_metrics(body: TurnsIn, call: CallScope, session: SessionDep) -> Ok:
    if not body.turns:
        return Ok()
    rows = [
        {"id": uuid.uuid4(), "organization_id": call.organization_id, "call_id": call.id}
        | t.model_dump()
        for t in body.turns
    ]
    result = await session.execute(
        insert(TurnMetric)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["call_id", "turn_no"])
        .returning(TurnMetric.id)
    )
    stored = len(result.all())
    await session.commit()
    return Ok(stored=stored)


class UsageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_seconds: float = Field(default=0, ge=0)
    stt_audio_seconds: float = Field(default=0, ge=0)
    llm_input_tokens: int = Field(default=0, ge=0)
    llm_output_tokens: int = Field(default=0, ge=0)
    llm_cache_read_tokens: int = Field(default=0, ge=0)
    tts_characters: int = Field(default=0, ge=0)


class SourcesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stt: Annotated[str, StringConstraints(max_length=80)] = ""
    llm: Annotated[str, StringConstraints(max_length=80)] = ""
    tts: Annotated[str, StringConstraints(max_length=80)] = ""


class CompletedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    end_reason: EndReason
    usage: UsageIn = Field(default_factory=UsageIn)
    sources: SourcesIn = Field(default_factory=SourcesIn)


UNITS = {
    "call_seconds": ("seconds", ""),
    "stt_audio_seconds": ("seconds", "stt"),
    "llm_input_tokens": ("tokens", "llm"),
    "llm_output_tokens": ("tokens", "llm"),
    "llm_cache_read_tokens": ("tokens", "llm"),
    "tts_characters": ("characters", "tts"),
}


@router.post("/calls/{call_id}/completed", response_model=Ok)
async def completed(body: CompletedIn, call: CallScope, session: SessionDep, redis: RedisDep) -> Ok:
    """End of the conversation: why it ended and what it used. Ending the call itself is the
    stream closing (keepCallAlive with nothing after <Stream>: Plivo hangs up); the hangup
    callback then settles the status as before.

    Safe to repeat and to arrive late (the voice-engine retries): the first end reason stays, a
    metric keeps the largest total reported (each report carries totals, not differences), and
    an opt-out is saved whatever the state of the call."""
    if call.end_reason is None:
        call.end_reason = body.end_reason
        if body.end_reason in CUT_SHORT:
            # The agent said that the team gets back to them: make that true.
            task = _followup(call, "human_callback", CUT_SHORT[body.end_reason])
            session.add(task)
            await emit(
                session, call.organization_id, "followup.created", {"followup_id": str(task.id)}
            )
        if body.end_reason == "vendor_credits":
            await pause_for_voice_outage(redis)
            if call.status in TERMINAL:  # the hangup was handled before this report
                await requeue_after_outage(session, call, datetime.now(UTC))
    if (
        body.end_reason == "opt_out"
        and call.to_e164 is not None
        and await session.scalar(
            select(Suppression.id).where(
                Suppression.organization_id == call.organization_id,
                Suppression.phone_e164 == call.to_e164,
            )
        )
        is None
    ):
        # Backstop for the in-call tool (compliance.md F1-F4): if `record-opt-out` never got
        # through, the number is suppressed here.
        await record_opt_out(
            session,
            call.organization_id,
            call.to_e164,
            reason="opt_out",
            source="call",
            call_id=call.id,
            note="call ended with an opt-out (voice agent)",
        )
    today = datetime.now(UTC).date()
    sources = body.sources.model_dump()
    rows = []
    for metric, quantity in body.usage.model_dump().items():
        if not quantity:
            continue
        unit, role = UNITS[metric]
        rows.append(
            {
                "id": uuid.uuid4(),
                "organization_id": call.organization_id,
                "call_id": call.id,
                "metric": metric,
                "quantity": Decimal(str(round(float(quantity), 3))),
                "unit": unit,
                "source": sources.get(role, "") if role else "",
                "usage_date": today,
            }
        )
    stored = 0
    if rows:
        stmt = insert(UsageRecord).values(rows)
        result = await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["call_id", "metric"],
                index_where=UsageRecord.call_id.isnot(None),
                set_={"quantity": stmt.excluded.quantity},
                where=UsageRecord.quantity < stmt.excluded.quantity,
            ).returning(UsageRecord.id)
        )
        stored = len(result.all())
    await session.commit()
    return Ok(stored=stored)


# ---------- tools ----------


@router.post("/calls/{call_id}/tools/retrieve-knowledge", response_model=RetrieveResponse)
async def tool_retrieve(
    body: RetrieveRequest,
    call: CallScope,
    session: SessionDep,
    embedder: EmbedderDep,
    settings: SettingsDep,
) -> RetrieveResponse:
    version = await session.get(AgentVersion, call.agent_version_id)
    if version is None:
        return RetrieveResponse(items=[])
    return await _retrieve(
        session,
        embedder,
        settings,
        org_id=call.organization_id,
        agent_id=version.agent_id,
        body=body,
    )


class FollowUpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    details: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    requested_time: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class FollowUpOut(BaseModel):
    followup_id: uuid.UUID
    kind: str


def _followup(call: Call, kind: str, details: str, requested_time: str = "") -> FollowUpTask:
    return FollowUpTask(
        id=uuid.uuid4(),
        organization_id=call.organization_id,
        call_id=call.id,
        contact_id=call.contact_id,
        kind=kind,
        status="open",
        details=details,
        requested_time=requested_time or None,
        source="voice_agent",
    )


@router.post("/calls/{call_id}/tools/send-information", response_model=FollowUpOut)
async def tool_send_information(
    body: FollowUpIn, call: CallScope, session: SessionDep
) -> FollowUpOut:
    task = _followup(call, "send_information", body.details)
    session.add(task)
    await emit(session, call.organization_id, "followup.created", {"followup_id": str(task.id)})
    await emit(
        session,
        call.organization_id,
        "information.requested",
        {"followup_id": str(task.id), "call_id": str(call.id)},
    )
    await session.commit()
    return FollowUpOut(followup_id=task.id, kind=task.kind)


class SlotsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""


class SlotsOut(BaseModel):
    agent_booking: bool  # False: the agent may only take a request
    slot_minutes: int
    now: str
    days: list[calendar.DaySlots]


def _day(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


async def _slots(session: SessionDep, org_id: uuid.UUID, body: SlotsIn) -> SlotsOut:
    org = await calendar.load_org(session, org_id)
    cfg = calendar.settings_of(org)
    days = await calendar.openings(session, org, _day(body.date)) if cfg.agent_booking else []
    return SlotsOut(
        agent_booking=cfg.agent_booking,
        slot_minutes=cfg.slot_minutes,
        now=calendar.spoken(datetime.now(ZoneInfo(org.timezone))),
        days=days,
    )


@router.post("/calls/{call_id}/tools/check-slots", response_model=SlotsOut)
async def tool_check_slots(body: SlotsIn, call: CallScope, session: SessionDep) -> SlotsOut:
    """Free times in the business's calendar, as it is right now."""
    return await _slots(session, call.organization_id, body)


class BookSlotIn(FollowUpIn):
    date: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""
    time: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)] = ""
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class BookSlotOut(calendar.Booked):
    kind: str = "book_slot"
    followup_id: uuid.UUID | None = None


@router.post("/calls/{call_id}/tools/book-slot", response_model=BookSlotOut)
async def tool_book_slot(body: BookSlotIn, call: CallScope, session: SessionDep) -> BookSlotOut:
    """Book a free slot in the calendar for the person on the call. When the business switched
    agent booking off, or there is no usable date and time, it becomes a follow-up instead and
    a person confirms."""
    org = await calendar.load_org(session, call.organization_id)
    day = _day(body.date)
    if calendar.settings_of(org).agent_booking and day and TIME.fullmatch(body.time):
        done = await calendar.book_for_call(
            session, org, call, day, body.time, name=body.name, details=body.details
        )
        await session.commit()
        return BookSlotOut(**done.model_dump())
    asked = body.requested_time or f"{body.date} {body.time}".strip()
    task = _followup(call, "book_slot", body.details, asked)
    session.add(task)
    await emit(session, call.organization_id, "followup.created", {"followup_id": str(task.id)})
    await session.commit()
    return BookSlotOut(booked=False, followup_id=task.id)


class OptOutOut(BaseModel):
    suppressed: bool


@router.post("/calls/{call_id}/tools/record-opt-out", response_model=OptOutOut)
async def tool_record_opt_out(call: CallScope, session: SessionDep) -> OptOutOut:
    """The caller asked not to be called again: suppress the number now, in this request
    (compliance.md F1-F4), whatever the state of the call."""
    if call.to_e164 is None:
        return OptOutOut(suppressed=False)
    await record_opt_out(
        session,
        call.organization_id,
        call.to_e164,
        reason="opt_out",
        source="call",
        call_id=call.id,
        note="asked on the call (voice agent)",
    )
    await session.commit()
    return OptOutOut(suppressed=True)


class TransferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class TransferOut(BaseModel):
    transferred: bool
    followup_id: uuid.UUID | None = None
    message: str


@router.post("/calls/{call_id}/tools/transfer-to-human", response_model=TransferOut)
async def tool_transfer(
    body: TransferIn,
    call: CallScope,
    session: SessionDep,
    settings: SettingsDep,
    provider: TelephonyDep,
) -> TransferOut:
    """Ask the provider to move the call to a <Dial> to the agent's handoff number. If that
    isn't possible, a human-callback follow-up is created instead and the agent says so."""
    version = await session.get(AgentVersion, call.agent_version_id)
    handoff = dict((version.config if version else {}).get("handoff") or {})
    number = handoff.get("transfer_number")
    problem = ""
    if not handoff.get("enabled") or not number:
        problem = "handoff is not enabled for this agent"
    elif call.status not in LIVE or not call.provider_call_id:
        problem = "the call is not live"
    else:
        url = callback_url(settings, call.provider, "transfer", call.organization_id, call.id)
        try:
            await provider.transfer(call.provider_call_id, xml_url=url, to_e164=str(number))
        except ProviderError as e:
            problem = f"transfer failed: {e}"[:200]
    if not problem:
        call.end_reason = "transferred"
        await session.commit()
        return TransferOut(transferred=True, message="Transferring the caller now.")
    log.warning("transfer not possible", extra={"call_id": str(call.id), "reason": problem})
    task = _followup(call, "human_callback", body.reason or "Caller asked for a person.")
    session.add(task)
    await emit(session, call.organization_id, "followup.created", {"followup_id": str(task.id)})
    await session.commit()
    return TransferOut(
        transferred=False,
        followup_id=task.id,
        message="No one can take the call right now; a person will call back.",
    )


# ---------- browser voice test (agent console) ----------


async def _retrieve(
    session: SessionDep,
    embedder: EmbedderDep,
    settings: SettingsDep,
    *,
    org_id: uuid.UUID,
    agent_id: uuid.UUID,
    body: RetrieveRequest,
) -> RetrieveResponse:
    try:
        hits = await retrieve(
            session,
            embedder,
            organization_id=org_id,
            agent_id=agent_id,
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


class TestTicketIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: Annotated[str, StringConstraints(min_length=20, max_length=100)]


@router.post("/test-sessions/claim")
async def claim_test_session(body: TestTicketIn, redis: RedisDep) -> dict[str, Any]:
    """The browser's single-use ticket (minted by POST /agents/{id}/test/voice-session) is the
    credential: it is deleted as it is read."""
    try:
        raw = await redis.getdel(TEST_TICKET_PREFIX + body.ticket)
    except RedisError as e:
        raise AppError("unavailable", "Test sessions are unavailable", 503) from e
    if not raw:
        raise AppError("invalid_ticket", "Invalid or expired test ticket", 401)
    data: dict[str, Any] = json.loads(raw)
    return data


@router.post("/agents/{agent_id}/test-retrieve", response_model=RetrieveResponse)
async def test_retrieve(  # noqa: PLR0917  (FastAPI dependencies)
    agent_id: uuid.UUID,
    body: RetrieveRequest,
    session: SessionDep,
    embedder: EmbedderDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> RetrieveResponse:
    """Knowledge for a browser test session (no call row): org from the service token."""
    if creds is None:
        raise _unauthorized()
    org_id = verify_service_token(settings, creds.credentials)
    await set_tenant(session, org_id=org_id)
    agent = await session.scalar(
        select(Agent.id).where(Agent.id == agent_id, Agent.organization_id == org_id)
    )
    if agent is None:
        raise AppError("agent_not_found", "Agent not found", 404)
    return await _retrieve(session, embedder, settings, org_id=org_id, agent_id=agent_id, body=body)


class TestUsageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    test_id: uuid.UUID
    usage: UsageIn
    sources: SourcesIn


@router.post("/test-usage", response_model=Ok)
async def test_usage(
    body: TestUsageIn,
    session: SessionDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Ok:
    """A browser test ended: charge the credits its listening, AI and voice used, once."""
    if creds is None:
        raise _unauthorized()
    org_id = verify_service_token(settings, creds.credentials)
    await set_tenant(session, org_id=org_id)
    items = [
        UsageItem(metric, Decimal(str(quantity)), str(getattr(body.sources, UNITS[metric][1])))
        for metric, quantity in body.usage.model_dump().items()
        if UNITS[metric][1]
    ]
    await billing.charge_usage(
        session, settings, org_id, items, "test_voice", record_id=body.test_id
    )
    await session.commit()
    return Ok()


@router.post("/calendar/test-slots", response_model=SlotsOut)
async def test_slots(
    body: SlotsIn,
    session: SessionDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> SlotsOut:
    """Real free times for a browser test session (read-only: a test never books)."""
    if creds is None:
        raise _unauthorized()
    org_id = verify_service_token(settings, creds.credentials)
    await set_tenant(session, org_id=org_id)
    return await _slots(session, org_id, body)
