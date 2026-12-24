"""Plivo callback payloads -> one normalized event (ADR 0002 #5).

Field names verified 2026-11-30 (plivo.com/docs/voice/api/calls "Callbacks",
/voice/xml/overview, /voice-agents/audio-streaming/concepts/audio-streaming-reference,
/voice/troubleshooting/hangup-causes):

- ring_url: CallUUID, RequestUUID, CallStatus=ringing, Event=Ring.
- answer_url: CallUUID, RequestUUID, CallStatus=in-progress, Event=StartApp.
- hangup_url: CallUUID, RequestUUID, CallStatus, StartTime, AnswerTime, EndTime; the XML overview
  also lists HangupCause, Duration, BillDuration, TotalCost. HangupCauseName/Code/HangupSource
  are read when present. Missing fields are tolerated.
- Record API callback: snake_case (call_uuid, recording_id, record_url, recording_duration);
  <Record> XML callbacks use CamelCase (RecordingID, RecordUrl, RecordingDuration). Both read.
- Stream status callback: CallUUID, StreamID, Event in {started, stopped, failed}.

The receiver-side idempotency keys follow Plivo's own guidance: CallUUID per callback type,
RecordingID for recordings, StreamID + Event for stream status.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

NO_ANSWER = {"noanswer", "ringtimeoutreached", "requesttimeout"}
BUSY = {"userbusy", "busyline", "busyeverywhere"}
# Answered, but our side never served the call: not a conversation.
APP_ERRORS = {"errorreachinganswerurl", "invalidanswerxml"}


@dataclass(frozen=True)
class PlivoEvent:
    kind: str  # answer | ring | hangup | recording | stream
    dedupe_key: str
    provider_call_id: str | None = None
    provider_request_id: str | None = None
    target_status: str | None = None  # our call status this event implies, if any
    answered: bool = False
    hangup_cause: str | None = None
    hangup_source: str | None = None
    duration_s: int | None = None
    billed_duration_s: int | None = None
    cost: Decimal | None = None
    stream_id: str | None = None
    stream_event: str | None = None
    recording_id: str | None = None
    recording_url: str | None = None
    recording_duration_s: int | None = None
    ended_at: datetime | None = None  # hangup: the provider's own end time


def _norm(value: str | None) -> str:
    return re.sub(r"[^a-z]", "", (value or "").lower())


def _get(payload: Mapping[str, str], *names: str) -> str | None:
    for name in names:
        value = payload.get(name)
        if value not in (None, ""):
            return str(value).strip()
    return None


def _int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def provider_time(value: object) -> datetime | None:
    """Plivo times: "2026-12-22 18:25:31" in UTC (checked on real callbacks), or with an offset
    in the call record API."""
    try:
        at = datetime.fromisoformat(str(value or "").strip())
    except ValueError:
        return None
    return at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)


def _fallback_key(kind: str, payload: Mapping[str, str]) -> str:
    digest = hashlib.sha256(json.dumps(dict(payload), sort_keys=True).encode()).hexdigest()
    return f"{kind}:sha:{digest[:40]}"


def hangup_status(call_status: str | None, cause: str | None, *, answered: bool) -> str:
    """Our terminal status for a Plivo hangup."""
    names = {_norm(cause)}
    if answered:
        return "failed" if names & APP_ERRORS else "completed"
    status = (call_status or "").lower()
    if status in ("no-answer", "timeout") or names & NO_ANSWER:
        return "no_answer"
    if status == "busy" or names & BUSY:
        return "busy"
    return "failed"  # rejected, unreachable, cancelled by the network, unknown


def _unwrap(payload: Mapping[str, str]) -> Mapping[str, str]:
    """The Record API callback sends its fields as one JSON string in `response` (seen on a
    real call, 2026-12-02); flatten it so the snake_case names are read like form fields."""
    raw = payload.get("response")
    if not raw:
        return payload
    try:
        inner = json.loads(raw)
    except (TypeError, ValueError):
        return payload
    if not isinstance(inner, dict):
        return payload
    flat = {str(k): str(v) for k, v in inner.items() if v is not None}
    return {**flat, **{k: v for k, v in payload.items() if k != "response"}}


def parse(kind: str, payload: Mapping[str, str]) -> PlivoEvent:
    payload = _unwrap(payload)
    call_uuid = _get(payload, "CallUUID", "call_uuid")
    request_uuid = _get(payload, "RequestUUID", "request_uuid")
    if kind in ("answer", "ring"):
        return PlivoEvent(
            kind=kind,
            dedupe_key=f"{kind}:{call_uuid}" if call_uuid else _fallback_key(kind, payload),
            provider_call_id=call_uuid,
            provider_request_id=request_uuid,
            target_status="answered" if kind == "answer" else "ringing",
            answered=kind == "answer",
        )
    if kind == "hangup":
        cause = _get(payload, "HangupCauseName", "HangupCause")
        billed = _int(_get(payload, "BillDuration"))
        answered = bool(_get(payload, "AnswerTime")) or bool(billed)
        return PlivoEvent(
            kind=kind,
            dedupe_key=f"hangup:{call_uuid}" if call_uuid else _fallback_key(kind, payload),
            provider_call_id=call_uuid,
            provider_request_id=request_uuid,
            target_status=hangup_status(_get(payload, "CallStatus"), cause, answered=answered),
            answered=answered,
            hangup_cause=cause,
            hangup_source=_get(payload, "HangupSource"),
            duration_s=_int(_get(payload, "Duration")),
            billed_duration_s=billed,
            cost=_decimal(_get(payload, "TotalCost")),
            ended_at=provider_time(_get(payload, "EndTime")),
        )
    if kind == "recording":
        rec_id = _get(payload, "RecordingID", "recording_id")
        return PlivoEvent(
            kind=kind,
            dedupe_key=f"recording:{rec_id}" if rec_id else _fallback_key(kind, payload),
            provider_call_id=call_uuid,
            recording_id=rec_id,
            recording_url=_get(payload, "RecordUrl", "record_url"),
            recording_duration_s=_int(_get(payload, "RecordingDuration", "recording_duration")),
        )
    if kind == "stream":
        stream_id = _get(payload, "StreamID", "StreamId", "stream_id")
        event = (_get(payload, "Event") or "").lower()
        return PlivoEvent(
            kind=kind,
            dedupe_key=(
                f"stream:{stream_id}:{event}" if stream_id else _fallback_key(kind, payload)
            ),
            provider_call_id=call_uuid,
            stream_id=stream_id,
            stream_event=event or None,
            target_status="in_progress" if event == "started" else None,
        )
    raise ValueError(f"unknown Plivo callback kind {kind!r}")
