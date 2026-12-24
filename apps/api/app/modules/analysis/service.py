"""Post-call analysis (Phase 7).

Order of decisions, cheapest and most certain first:
1. The call never became a conversation (no answer, busy, failed, cancelled, blocked): the
   outcome is a telephony fact. No model call (source "telephony", confidence 1).
2. Answered but the person said nothing: outcome "no_speech" by rule (source "rules").
3. Otherwise the analysis model reads the transcript (source "llm"): structured JSON,
   validated in Pydantic, one retry with the validation errors if it doesn't validate,
   evidence quotes checked against the transcript, token usage recorded.

Human corrections never touch `result` (the AI original). The typed columns show the latest
correction, else the AI value. The follow-up rules (rules.py) run after an LLM analysis.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.settings import ApiSettings
from app.modules.agents.models import AgentVersion
from app.modules.analysis.analyzer import ANALYSIS_MODELS, AnalysisError, Analyzer
from app.modules.analysis.models import AnalysisCorrection, AnalysisQueue, CallAnalysis
from app.modules.analysis.prompt import PROMPT_VERSION, SYSTEM, Line, render_user
from app.modules.analysis.rules import followups_for
from app.modules.analysis.schema import (
    ENGAGEMENTS,
    INTENTS,
    NEXT_ACTIONS,
    NO_SPEECH,
    OUTCOMES,
    QUALIFICATIONS,
    SENTIMENTS,
    CallAnalysisResult,
    check_evidence,
)
from app.modules.appointments.models import Appointment
from app.modules.calls.models import Call
from app.modules.calls.state import TERMINAL
from app.modules.conversations.models import FollowUpTask, TranscriptSegment, UsageRecord
from app.modules.integrations.events import emit
from app.modules.organizations.models import Organization

log = logging.getLogger(__name__)

# Plain words for the owner; the provider's own code stays on the call (`hangup_cause`).
NO_CONVERSATION = {
    "no_answer": "Nobody answered the call.",
    "busy": "The line was busy.",
    "failed": "The call could not be connected.",
    "cancelled": "The call was cancelled before anyone answered.",
    "blocked_compliance": "Not called: a calling rule stopped it.",
}
TELEPHONY_OUTCOMES = {
    "no_answer": "no_answer",
    "busy": "busy",
    "failed": "failed",
    "blocked_compliance": "other",  # nothing failed: a rule stopped it (the status says so)
    "cancelled": "other",
}
LEASE_S = 300
ERASED = "[erased]"
TOO_OLD = "[deleted: too old]"  # telephony/retention.py

# Correctable fields: name -> allowed values (None = free value, checked in `_check_value`).
CORRECTABLE: dict[str, tuple[str, ...] | None] = {
    "outcome": OUTCOMES,
    "buying_intent": INTENTS,
    "sentiment": SENTIMENTS,
    "engagement": ENGAGEMENTS,
    "qualification": QUALIFICATIONS,
    "next_action": NEXT_ACTIONS,
    "satisfaction_score": None,
    "summary": None,
}
LABEL_FIELDS = (
    "outcome",
    "buying_intent",
    "sentiment",
    "engagement",
    "qualification",
    "next_action",
)


# ---------- queue ----------


async def requeue(session: AsyncSession, call: Call, settings: ApiSettings) -> None:
    """Analyse again now (a manager's request): eligible on the next sweep."""
    due = datetime.now(UTC) - timedelta(seconds=settings.analysis_delay_s)
    await session.execute(
        pg_insert(AnalysisQueue)
        .values(call_id=call.id, organization_id=call.organization_id, due_at=due, attempts=0)
        .on_conflict_do_update(index_elements=["call_id"], set_={"due_at": due, "attempts": 0})
    )


async def claim(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: ApiSettings,
    now: datetime | None = None,
    limit: int = 20,
) -> list[tuple[uuid.UUID, uuid.UUID, int]]:
    """Take due calls (org, call, attempt) and lease them for LEASE_S. A worker that dies
    mid-analysis leaves the lease to expire, and the call is claimed again."""
    at = now or datetime.now(UTC)
    async with sessionmaker() as s:
        rows = (
            (
                await s.execute(
                    select(AnalysisQueue)
                    .where(
                        AnalysisQueue.due_at <= at - timedelta(seconds=settings.analysis_delay_s)
                    )
                    .order_by(AnalysisQueue.due_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        out = []
        for r in rows:
            r.attempts += 1
            r.due_at = at + timedelta(seconds=LEASE_S)
            out.append((r.organization_id, r.call_id, r.attempts))
        await s.commit()
    return out


async def transcript_deleted(session: AsyncSession, call_id: uuid.UUID) -> bool:
    found = await session.scalar(
        select(TranscriptSegment.id)
        .where(TranscriptSegment.call_id == call_id, TranscriptSegment.text.in_((ERASED, TOO_OLD)))
        .limit(1)
    )
    return found is not None


async def dequeue(session: AsyncSession, call_id: uuid.UUID) -> None:
    await session.execute(delete(AnalysisQueue).where(AnalysisQueue.call_id == call_id))


# ---------- analysis ----------


async def _row(session: AsyncSession, call: Call) -> CallAnalysis:
    row = (
        await session.execute(select(CallAnalysis).where(CallAnalysis.call_id == call.id))
    ).scalar_one_or_none()
    if row is None:
        row = CallAnalysis(
            organization_id=call.organization_id,
            call_id=call.id,
            status="pending",
            source="llm",
            result={},
            input_tokens=0,
            output_tokens=0,
            attempts=0,
        )
        session.add(row)
        await session.flush()
    return row


def _fact(outcome: str, summary: str) -> dict[str, Any]:
    return {
        "outcome": {"value": outcome, "confidence": 1.0, "evidence": []},
        "summary": {
            "short": summary,
            "customer_requirements": [],
            "key_points": [],
            "next_steps": [],
        },
    }


async def _model_for(session: AsyncSession, call: Call, settings: ApiSettings) -> str:
    org = await session.get(Organization, call.organization_id)
    chosen = str((org.settings if org else {}).get("analysis_model") or "")
    return chosen if chosen in ANALYSIS_MODELS else settings.analysis_model


async def _run_model(
    analyzer: Analyzer, model: str, user: str
) -> tuple[CallAnalysisResult, str, int, int]:
    """One call, and one retry with the validation errors if the reply doesn't validate."""
    tokens_in = tokens_out = 0
    correction: str | None = None
    for attempt in (1, 2):
        raw = await analyzer.analyse(model=model, system=SYSTEM, user=user, correction=correction)
        tokens_in += raw.input_tokens
        tokens_out += raw.output_tokens
        try:
            return CallAnalysisResult.model_validate(raw.data), raw.model, tokens_in, tokens_out
        except ValidationError as e:
            if attempt == 2:
                raise AnalysisError("The model's answer did not match the schema twice.") from e
            problems = "; ".join(
                f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:10]
            )
            correction = (
                f"Your previous answer was invalid ({problems}). Answer again, fixing these."
            )
    raise AssertionError("unreachable")  # pragma: no cover


async def analyse_call(
    session: AsyncSession,
    settings: ApiSettings,
    analyzer: Analyzer,
    call_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> str:
    """Analyse one call in the session's tenant. Returns what happened ("llm", "telephony",
    "rules", "not_ended", "missing"). Raises AnalysisError when the model call fails.
    A finished analysis emits `call.analyzed` (Phase 9 webhooks/integrations)."""
    at = now or datetime.now(UTC)
    what = await _analyse_call(session, settings, analyzer, call_id, at)
    if what in ("llm", "telephony", "rules"):
        call = await session.get(Call, call_id)
        assert call is not None  # noqa: S101  (just analysed)
        await emit(
            session, call.organization_id, "call.analyzed", {"call_id": str(call_id)}, now=at
        )
        row = await _row(session, call)
        if what == "llm" and (
            row.outcome in ("interested", "meeting_scheduled") or row.buying_intent == "high"
        ):
            await emit(
                session, call.organization_id, "lead.interested", {"call_id": str(call_id)}, now=at
            )
    return what


async def _analyse_call(
    session: AsyncSession, settings: ApiSettings, analyzer: Analyzer, call_id: uuid.UUID,
    at: datetime,
) -> str:  # fmt: skip
    call = await session.get(Call, call_id)
    if call is None:
        return "missing"
    if call.status not in TERMINAL:
        return "not_ended"
    row = await _row(session, call)
    row.attempts += 1

    if call.status in TELEPHONY_OUTCOMES:
        outcome = TELEPHONY_OUTCOMES[call.status]
        _store(row, _fact(outcome, NO_CONVERSATION[call.status]), "telephony", at)
        await _apply_corrections(session, row)
        return "telephony"

    segments = (
        (
            await session.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.call_id == call.id)
                .order_by(TranscriptSegment.seq)
            )
        )
        .scalars()
        .all()
    )
    caller_spoke = any(
        s.speaker == "caller" and s.text.strip() and s.text != ERASED for s in segments
    )
    if not caller_spoke:
        why = "The call connected but the person did not speak."
        _store(row, _fact(NO_SPEECH, why), "rules", at)
        await _apply_corrections(session, row)
        return "rules"

    version = await session.get(AgentVersion, call.agent_version_id)
    objective = str((version.config if version else {}).get("primary_objective") or "")
    lines = [Line(s.seq, s.speaker, s.text) for s in segments]
    user = render_user(objective, lines, max_chars=settings.analysis_max_transcript_chars)
    model = await _model_for(session, call, settings)
    parsed, used_model, tokens_in, tokens_out = await _run_model(analyzer, model, user)

    result = parsed.model_dump()
    result["dropped_evidence"] = check_evidence(result, {s.seq: s.text for s in segments})
    _store(row, result, "llm", at)
    row.model = used_model
    row.prompt_version = PROMPT_VERSION
    row.input_tokens += tokens_in
    row.output_tokens += tokens_out
    await _apply_corrections(session, row)
    await _record_usage(session, call, used_model, (tokens_in, tokens_out), at)
    await add_missing_followups(session, call, row)
    return "llm"


def _store(row: CallAnalysis, result: dict[str, Any], source: str, at: datetime) -> None:
    row.result = result
    row.source = source
    row.status = "done"
    row.error = None
    row.analysed_at = at
    if source != "llm":
        row.model = None
        row.prompt_version = None
    for f in CORRECTABLE:
        setattr(row, f, ai_value(row, f))


def mark_failed(row: CallAnalysis, error: str) -> None:
    row.status = "failed"
    row.error = error[:300]


async def failed(session: AsyncSession, call_id: uuid.UUID, error: str) -> None:
    call = await session.get(Call, call_id)
    if call is None:
        return
    row = await _row(session, call)
    mark_failed(row, error)


async def _record_usage(
    session: AsyncSession, call: Call, model: str, tokens: tuple[int, int], at: datetime
) -> None:
    tokens_in, tokens_out = tokens
    for metric, qty in (
        ("analysis_input_tokens", tokens_in),
        ("analysis_output_tokens", tokens_out),
    ):
        stmt = pg_insert(UsageRecord).values(
            id=uuid.uuid4(),
            organization_id=call.organization_id,
            call_id=call.id,
            metric=metric,
            quantity=Decimal(qty),
            unit="tokens",
            source=model,
            usage_date=at.date(),
        )
        # A re-run adds to the cost; the row stays one per (call, metric).
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["call_id", "metric"],
                index_where=UsageRecord.call_id.is_not(None),
                set_={"quantity": UsageRecord.quantity + stmt.excluded.quantity},
            )
        )


async def add_missing_followups(
    session: AsyncSession, call: Call, row: CallAnalysis, *, callback_only: bool = False
) -> None:
    """`callback_only`: a person corrected the outcome to "callback requested", so that one is
    needed also beside a booking or another task."""
    existing = (
        await session.execute(select(FollowUpTask.kind).where(FollowUpTask.call_id == call.id))
    ).scalars()
    kinds = set(existing)
    # The agent already booked it in the calendar: nothing left for a person to book.
    if await session.scalar(select(Appointment.id).where(Appointment.call_id == call.id).limit(1)):
        kinds.add("book_slot")
    if callback_only:
        kinds &= {"callback", "human_callback"}
    for task in followups_for(row, kinds):
        if callback_only and task.kind != "callback":
            continue
        row_id = uuid.uuid4()
        session.add(
            FollowUpTask(
                id=row_id,
                organization_id=call.organization_id,
                call_id=call.id,
                contact_id=call.contact_id,
                kind=task.kind,
                status="open",
                details=task.details,
                source=task.source,
            )
        )
        await emit(session, call.organization_id, "followup.created", {"followup_id": str(row_id)})


# ---------- values and corrections ----------


def ai_value(row: CallAnalysis, field: str) -> Any:
    r = row.result or {}
    if field in LABEL_FIELDS:
        return (r.get(field) or {}).get("value")
    if field == "satisfaction_score":
        return (r.get("satisfaction") or {}).get("score")
    if field == "summary":
        return (r.get("summary") or {}).get("short")
    raise KeyError(field)


async def corrections_for(session: AsyncSession, row: CallAnalysis) -> list[AnalysisCorrection]:
    return list(
        (
            await session.execute(
                select(AnalysisCorrection)
                .where(AnalysisCorrection.call_analytics_id == row.id)
                .order_by(AnalysisCorrection.created_at, AnalysisCorrection.id)
            )
        ).scalars()
    )


async def _apply_corrections(session: AsyncSession, row: CallAnalysis) -> None:
    """Typed columns = latest correction per field, else the AI value."""
    for c in await corrections_for(session, row):
        setattr(row, c.field, c.corrected_value)


def check_value(field: str, value: Any) -> Any:
    """The corrected value, normalised; raises ValueError with a readable message."""
    if field not in CORRECTABLE:
        raise ValueError(f"{field} can't be corrected")
    allowed = CORRECTABLE[field]
    if allowed is not None:
        if value not in allowed:
            raise ValueError(f"{field} must be one of: {', '.join(allowed)}")
        return value
    if field == "satisfaction_score":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise ValueError("satisfaction_score must be a whole number from 0 to 100")
        return value
    text = str(value or "").strip()
    if not text or len(text) > 1000:
        raise ValueError("summary must be 1 to 1000 characters")
    return text


async def add_correction(
    session: AsyncSession,
    row: CallAnalysis,
    *,
    field: str,
    value: Any,
    note: str,
    user_id: uuid.UUID,
) -> AnalysisCorrection:
    corrected = check_value(field, value)
    c = AnalysisCorrection(
        organization_id=row.organization_id,
        call_analytics_id=row.id,
        field=field,
        ai_value=ai_value(row, field),
        corrected_value=corrected,
        note=note.strip()[:500],
        corrected_by=user_id,
    )
    session.add(c)
    setattr(row, field, corrected)
    await session.flush()
    if field == "outcome" and corrected == "callback_requested":
        # A person says the caller wants a call back: the work must show in Follow-ups (once).
        call = await session.get(Call, row.call_id)
        if call is not None:
            await add_missing_followups(session, call, row, callback_only=True)
    return c


# ---------- erasure (DPDP) ----------


async def erase_for_calls(session: AsyncSession, call_ids: Any) -> None:
    """What the analysis said about these calls is personal data: blank the AI result and
    summaries, and the free text in corrections. Labels (intent, outcome) stay for analytics."""
    await session.execute(
        update(CallAnalysis)
        .where(CallAnalysis.call_id.in_(call_ids))
        .values(result={"erased": True}, summary=ERASED)
    )
    analysis_ids = select(CallAnalysis.id).where(CallAnalysis.call_id.in_(call_ids))
    await session.execute(
        update(AnalysisCorrection)
        .where(
            AnalysisCorrection.call_analytics_id.in_(analysis_ids),
            AnalysisCorrection.field == "summary",
        )
        .values(ai_value=ERASED, corrected_value=ERASED)
    )
    await session.execute(
        update(AnalysisCorrection)
        .where(AnalysisCorrection.call_analytics_id.in_(analysis_ids))
        .values(note="")
    )
