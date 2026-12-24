"""Call API shapes (Phase 5). The full call-detail page (transcript, analysis) is Phase 7."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints


class CallSummary(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    attempt_no: int
    provider: str
    direction: str = "outbound"  # inbound: to_masked is the caller
    to_masked: str
    status: str
    outcome: str | None
    queued_at: datetime  # when it was planned
    called_at: datetime  # when it was dialled; while it waits, when it is due
    answered_at: datetime | None
    ended_at: datetime | None
    duration_s: int | None
    billed_duration_s: int | None


class CallListItem(CallSummary):
    """A row of the call history (Phase 8): names and the displayed analysis values."""

    contact_name: str | None = None
    campaign_name: str | None = None
    agent_id: uuid.UUID | None = None
    agent_name: str | None = None
    analysis_outcome: str | None = None
    buying_intent: str | None = None
    sentiment: str | None = None
    cost_inr: Decimal | None = None  # total of calls/costs.py; None before the call ends
    summary: str | None = None  # the analysis summary
    reason: str = ""  # why a failed or blocked call never reached the person
    hangup_cause: str | None = None  # what the phone network said; the web puts it in plain words


class CallPage(BaseModel):
    items: list[CallListItem]
    total: int
    page: int
    page_size: int


class CallViews(BaseModel):
    """How many calls each quick view of the calls page holds, and its headline numbers."""

    all: int
    live: int
    interested: int
    unanswered: int
    incoming: int
    problems: int
    answered: int
    talk_s: int
    answer_rate: float | None = None  # as in Analytics: picked up / dialled


class NamedRef(BaseModel):
    id: uuid.UUID
    name: str


class AgentRef(NamedRef):
    version_no: int


class CallEventOut(BaseModel):
    from_status: str | None
    to_status: str
    source: str
    reason: str
    ignored: bool
    occurred_at: datetime


class WebhookOut(BaseModel):
    id: uuid.UUID
    event_type: str
    signature_valid: bool
    received_at: datetime
    processed_at: datetime | None
    process_error: str | None
    payload: dict[str, Any]


class RecordingOut(BaseModel):
    id: uuid.UUID
    status: str
    duration_s: int | None
    size_bytes: int | None
    attempts: int
    last_error: str | None
    stored: bool


class TranscriptSegmentOut(BaseModel):
    seq: int
    speaker: str
    text: str
    language: str | None
    start_ms: int | None
    end_ms: int | None
    interrupted: bool


class TurnMetricOut(BaseModel):
    turn_no: int
    vad_stop_ms: int | None
    stt_final_ms: int | None
    turn_detect_ms: int | None
    llm_first_token_ms: int | None
    tts_first_byte_ms: int | None
    total_ms: int


class UsageOut(BaseModel):
    metric: str
    quantity: Decimal
    unit: str
    source: str


class CostLineOut(BaseModel):
    key: str
    label: str
    detail: str
    amount_inr: Decimal
    # billed: the provider's own charge; estimate: usage x list price; share: hosting spread
    # over a month's calls; unpriced: no price known
    basis: str


class CallCostOut(BaseModel):
    """What the call cost, in rupees (calls/costs.py). Estimates except `billed` lines."""

    lines: list[CostLineOut]
    total_inr: Decimal
    total_usd: Decimal
    per_minute_inr: Decimal | None
    usd_inr: Decimal
    notes: list[str] = []


class FollowUpOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    details: str
    requested_time: str | None
    created_at: datetime


class CallAppointmentOut(BaseModel):
    """A booking the agent made on this call (organization time)."""

    id: uuid.UUID
    date: str
    time: str
    status: str
    name: str
    details: str


class CallDetail(CallSummary):
    agent_version_id: uuid.UUID
    from_e164: str | None
    to_e164: str | None
    provider_call_id: str | None
    provider_request_id: str | None
    hangup_cause: str | None
    hangup_source: str | None
    cost_amount: Decimal | None
    cost_currency: str | None
    error: dict[str, Any] | None
    blocked_reasons: list[str]
    events: list[CallEventOut]
    webhooks: list[WebhookOut]
    recordings: list[RecordingOut]
    # Phase 6
    end_reason: str | None = None
    transcript: list[TranscriptSegmentOut] = []
    turn_metrics: list[TurnMetricOut] = []
    usage: list[UsageOut] = []
    followups: list[FollowUpOut] = []
    appointments: list[CallAppointmentOut] = []
    # Phase 8
    contact: NamedRef | None = None
    campaign: NamedRef | None = None
    agent: AgentRef | None = None
    cost: CallCostOut | None = None


class TestCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: uuid.UUID
    to: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    phone_number_id: uuid.UUID | None = None
    # Needed for a number that is not one of the org's test numbers: the caller confirms the
    # person agreed to this call from an AI agent (audited).
    consent_confirmed: bool = False


class RecordingLink(BaseModel):
    url: str
    expires_in_s: int


class TestNumberCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    consent_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    # The manager confirms the person agreed to receive test calls from an AI agent.
    consent_confirmed: bool


class TestNumberOut(BaseModel):
    id: uuid.UUID
    e164: str
    label: str
    consent_note: str
    created_at: datetime
