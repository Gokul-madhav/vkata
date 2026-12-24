"""Provider callbacks -> durable webhook rows -> call state (docs/telephony.md section 4,
ADR 0002).

The api endpoint stores the raw callback (`record_webhook`) and answers fast; the worker runs
`process_webhook`. The Answer URL is the exception: Plivo waits for its XML, so `answer_call`
runs inline (one row lock, no external calls).

Every state change goes through the state machine (`handle_provider_event` ->
`apply_transition`), which writes `call_events` in the same transaction and ignores late or
repeated facts. Follow-up work (start or fetch a recording) is returned to the caller, which
enqueues it after commit.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import ApiSettings
from app.modules.agents.models import AgentVersion
from app.modules.billing.service import talk_limit_s
from app.modules.calls.models import PHONE_KEYS, Call, CallWebhookEvent, Recording
from app.modules.calls.state import TERMINAL
from app.modules.campaigns.dispatcher import handle_provider_event
from app.modules.telephony.callbacks import callback_url, session_token
from app.modules.telephony.plivo import xml
from app.modules.telephony.plivo.events import PlivoEvent, parse
from app.modules.telephony.recordings import PURGE_RECORDINGS

log = logging.getLogger(__name__)

START_RECORDING = "telephony.start_recording"
FETCH_RECORDING = "telephony.fetch_recording"
PROCESS_WEBHOOK = "telephony.process_webhook"
CLOCK_SLACK = timedelta(minutes=5)
NO_STREAM_KEYS = ("no_charge", "no_stream")
LIVE_FOR_ANSWER = ("initiating", "ringing", "answered", "in_progress")
REENQUEUE_AFTER = timedelta(seconds=30)


@dataclass(frozen=True)
class FollowUp:
    task: str
    args: tuple[str, ...]


async def record_webhook(
    s: AsyncSession,
    *,
    organization_id: uuid.UUID,
    call_id: uuid.UUID,
    provider: str,
    event: PlivoEvent,
    payload: dict[str, Any],
    signature_valid: bool,
) -> uuid.UUID | None:
    """Insert the raw callback and return its id. A repeat (a provider retry) returns None,
    unless the stored copy is still unprocessed after REENQUEUE_AFTER (its task was lost, for
    example while Redis was down): then that copy's id comes back so the caller enqueues it
    again. Callbacks with a bad signature are kept for inspection under their own key, so a
    forged request can never take the dedupe key of the real one. A person erased while the call
    is live: the callbacks still come and end the call (they carry our call id), but the phone
    numbers in them are not stored again."""
    known = (await s.execute(select(Call.id, Call.to_e164).where(Call.id == call_id))).first()
    exists = known.id if known else None
    if known and known.to_e164 is None:
        payload = {k: v for k, v in payload.items() if k not in PHONE_KEYS}
    key = event.dedupe_key if signature_valid else f"invalid:{uuid.uuid4().hex}"
    stmt = (
        insert(CallWebhookEvent)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            call_id=exists,
            provider=provider,
            event_type=event.kind,
            dedupe_key=key[:200],
            provider_call_id=event.provider_call_id,
            payload=payload,
            signature_valid=signature_valid,
        )
        .on_conflict_do_nothing(index_elements=["provider", "dedupe_key"])
        .returning(CallWebhookEvent.id)
    )
    inserted = (await s.execute(stmt)).scalar_one_or_none()
    if inserted is not None or not signature_valid:
        return inserted
    return await s.scalar(
        select(CallWebhookEvent.id).where(
            CallWebhookEvent.provider == provider,
            CallWebhookEvent.dedupe_key == key[:200],
            CallWebhookEvent.processed_at.is_(None),
            # A burst of repeats while the first task is still queued adds nothing.
            CallWebhookEvent.received_at < func.now() - REENQUEUE_AFTER,
        )
    )


def _note_ids(call: Call, event: PlivoEvent, now: datetime) -> None:
    if event.provider_call_id and not call.provider_call_id:
        call.provider_call_id = event.provider_call_id
    if event.provider_request_id and not call.provider_request_id:
        call.provider_request_id = event.provider_request_id
    call.last_provider_event_at = now


def disclosures(config: dict[str, Any]) -> str:
    parts = (config.get("ai_disclosure_line"), config.get("recording_disclosure_line"))
    return " ".join(str(p).strip() for p in parts if p and str(p).strip())


def should_record(settings: ApiSettings, config: dict[str, Any]) -> bool:
    """Record only when the recording disclosure is actually spoken on the call: by the
    Answer XML's <Speak> (ANSWER_SPEAK_DISCLOSURES), or, from Phase 6, by the voice pipeline,
    which reports `disclosures_spoken` and only then is recording started."""
    return settings.record_calls and bool(
        str(config.get("recording_disclosure_line") or "").strip()
    )


def records_silently(settings: ApiSettings, config: dict[str, Any]) -> bool:
    """Local development only (RECORD_CALLS_SILENTLY): record a call whose agent has no
    recording line. Starts at answer, because no `disclosures_spoken` event will come."""
    return (
        settings.record_calls
        and settings.record_calls_silently
        and not should_record(settings, config)
    )


async def transfer_xml(s: AsyncSession, settings: ApiSettings, call_id: uuid.UUID) -> str:
    """The XML Plivo fetches after our Transfer request: dial the agent's handoff number with
    the number we called from as caller id. Anything unexpected hangs up."""
    call = await s.get(Call, call_id)
    if call is None or call.status not in ("answered", "in_progress"):
        return xml.hangup_response()
    version = await s.get(AgentVersion, call.agent_version_id)
    handoff = dict((version.config if version else {}).get("handoff") or {})
    number = handoff.get("transfer_number")
    if not handoff.get("enabled") or not number:
        return xml.hangup_response()
    return xml.dial_response(
        to_e164=str(number), caller_id=call.from_e164, timeout_s=settings.transfer_ring_timeout_s
    )


async def answer_call(
    s: AsyncSession,
    settings: ApiSettings,
    *,
    provider: str,
    call_id: uuid.UUID,
    event: PlivoEvent,
    now: datetime | None = None,
) -> tuple[str, list[FollowUp]]:
    """The Answer URL: XML that connects the call to the voice-engine, or hangs up."""
    when = now or datetime.now(UTC)
    call = await s.get(Call, call_id, with_for_update=True)
    if call is None or call.status not in LIVE_FOR_ANSWER:
        log.info("answer for a call that is not live; hanging up", extra={"call_id": str(call_id)})
        return xml.hangup_response(), []
    _note_ids(call, event, when)
    outcome = await handle_provider_event(s, call.id, "answered", settings, occurred_at=when)
    first_answer = outcome.applied or outcome.previous == "answered"
    return await connect_xml(s, settings, call, provider, when, first_answer=first_answer)


async def connect_xml(
    s: AsyncSession,
    settings: ApiSettings,
    call: Call,
    provider: str,
    when: datetime,
    *,
    first_answer: bool,
    ring_s: int = 0,
) -> tuple[str, list[FollowUp]]:
    """XML that connects an answered call (outgoing or incoming) to the voice-engine, and
    the recording to start, if any. `ring_s` (incoming calls): let it ring first; then the
    call is not picked up yet, so recording starts when the voice stream connects instead
    (internal.py open_voice_session)."""
    version = await s.get(AgentVersion, call.agent_version_id)
    config: dict[str, Any] = dict(version.config) if version else {}
    max_s = talk_limit_s(call, int(config.get("max_call_duration_s") or 300))
    speak = disclosures(config) if settings.answer_speak_disclosures else ""
    body = xml.stream_response(
        ws_url=f"{settings.public_voice_ws_url.rstrip('/')}/ws/plivo",
        session_token=session_token(settings, call.organization_id, call.id, now=when.timestamp()),
        content_type=settings.stream_content_type,
        stream_timeout_s=max_s + settings.call_time_limit_buffer_s,
        status_callback_url=callback_url(
            settings, provider, "stream", call.organization_id, call.id
        ),
        speak_text=speak,
        wait_s=ring_s,
    )
    follow: list[FollowUp] = []
    spoken_then_record = settings.answer_speak_disclosures and should_record(settings, config)
    if first_answer and not ring_s and (spoken_then_record or records_silently(settings, config)):
        follow.append(FollowUp(START_RECORDING, (str(call.organization_id), str(call.id))))
    return body, follow


async def process_webhook(  # noqa: PLR0912  (one branch per callback kind)
    s: AsyncSession, settings: ApiSettings, event_id: uuid.UUID, *, now: datetime | None = None
) -> list[FollowUp]:
    """Apply one stored callback. Idempotent: a processed row is skipped. Caller commits."""
    when = now or datetime.now(UTC)
    row = (
        await s.execute(
            select(CallWebhookEvent).where(CallWebhookEvent.id == event_id).with_for_update()
        )
    ).scalar_one_or_none()
    if row is None or row.processed_at is not None:
        return []
    row.attempts += 1
    row.processed_at = when
    if not row.signature_valid:
        row.process_error = "invalid signature"
        return []
    if row.call_id is None:
        row.process_error = "unmatched call"
        return []
    event = parse(row.event_type, row.payload)
    call = await s.get(Call, row.call_id, with_for_update=True)
    if call is None:
        row.process_error = "unmatched call"
        return []
    _note_ids(call, event, when)
    follow: list[FollowUp] = []
    if event.kind == "ring":
        await handle_provider_event(s, call.id, "ringing", settings, occurred_at=when)
    elif event.kind == "answer":
        pass  # applied inline by the Answer URL
    elif event.kind == "hangup":
        target = event.target_status or "failed"
        if call.status in ("answered", "in_progress") and target in ("no_answer", "busy"):
            target = "completed"  # we saw the answer ourselves
        if call.status == "answered" and not call.stream_id and call.end_reason is None:
            # Picked up, but our voice never connected: they heard silence. Not charged.
            call.error = {**(call.error or {}), "no_charge": True, "no_stream": True}
        outcome = await handle_provider_event(
            s,
            call.id,
            target,
            settings,
            hangup_cause=event.hangup_cause,
            # Without the provider's end time: when the news came, not when we got to it.
            occurred_at=end_time(call, event.ended_at, min(when, row.received_at)),
            reason=event.hangup_cause or "",
        )
        _enrich(call, event)  # the provider's talk time wins over our own clock
        if not outcome.applied and call.status in TERMINAL:
            log.info("hangup for an ended call; details kept", extra={"call_id": str(call.id)})
    elif event.kind == "stream":
        if event.stream_id and not call.stream_id:
            call.stream_id = event.stream_id
        if (call.error or {}).get("no_stream"):  # the news came late: it did connect
            kept = {k: v for k, v in (call.error or {}).items() if k not in NO_STREAM_KEYS}
            call.error = kept or None
        if event.stream_event == "started":
            await handle_provider_event(
                s, call.id, "in_progress", settings, occurred_at=when, reason="stream started"
            )
    elif event.kind == "recording":
        rec_id = await upsert_recording(s, call, row.provider, event)
        if rec_id is not None and call.to_e164 is None:  # erased during the call
            follow.append(FollowUp(PURGE_RECORDINGS, (str(call.organization_id), str(rec_id))))
        elif rec_id is not None:
            follow.append(FollowUp(FETCH_RECORDING, (str(call.organization_id), str(rec_id))))
    return follow


def end_time(call: Call, reported: datetime | None, now: datetime) -> datetime:
    """When the call ended: the provider's time, so a late callback (busy worker) does not
    stretch the call. Never in the future or before the answer (theirs has whole seconds); a time
    far from the call itself is not trusted."""
    if reported is None:
        return now
    began = call.answered_at or call.dispatched_at or call.queued_at
    if reported > now + CLOCK_SLACK or (began is not None and reported < began - CLOCK_SLACK):
        return now
    return min(now, max(reported, began) if began is not None else reported)


def _enrich(call: Call, event: PlivoEvent) -> None:
    """Billing and hangup details. Kept even when the status can no longer change."""
    if event.billed_duration_s is not None:
        call.billed_duration_s = event.billed_duration_s
    if event.cost is not None:
        call.cost_amount = event.cost
    if event.hangup_source:
        call.hangup_source = event.hangup_source[:30]
    if event.hangup_cause:
        call.hangup_cause = event.hangup_cause[:60]
    if event.duration_s is not None and (event.answered or call.answered_at is not None):
        call.duration_s = event.duration_s


async def upsert_recording(
    s: AsyncSession, call: Call, provider: str, event: PlivoEvent
) -> uuid.UUID | None:
    """The recording's file is final: mark it due for copying. Returns its id, or None if it
    has nothing to fetch or is already stored."""
    if not event.recording_id or not event.recording_url:
        return None
    rec = (
        await s.execute(
            select(Recording)
            .where(
                Recording.provider == provider,
                Recording.provider_recording_id == event.recording_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if rec is None:
        rec = Recording(
            organization_id=call.organization_id,
            call_id=call.id,
            provider=provider,
            provider_recording_id=event.recording_id,
        )
        s.add(rec)
    if rec.status in ("stored", "deleted"):
        return None
    rec.source_url = event.recording_url[:1000]
    rec.duration_s = event.recording_duration_s
    rec.status = "pending"
    if call.to_e164 is None:  # the person was erased: never copied, removed at the provider
        rec.status, rec.source_url = "deleted", None
    await s.flush()
    return rec.id
