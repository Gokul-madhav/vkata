"""The call state machine (call-lifecycle.md section 1). Transitions are deterministic code
driven only by the dispatcher, provider events, voice-engine lifecycle events and
reconciliation; never by an LLM."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analysis.models import AnalysisQueue
from app.modules.calls.models import Call, CallEvent
from app.modules.campaigns.live import mark_changed
from app.modules.integrations.events import emit

Source = Literal["dispatcher", "provider", "voice_engine", "api", "reconciler"]

TERMINAL = frozenset(
    {"completed", "no_answer", "busy", "failed", "cancelled", "blocked_compliance"}
)
RANK = {
    "queued": 0,
    "validating": 1,
    "initiating": 2,
    "ringing": 3,
    "answered": 4,
    "in_progress": 5,
    **dict.fromkeys(TERMINAL, 9),
}
ALLOWED: dict[str, frozenset[str]] = {
    "queued": frozenset({"validating", "cancelled"}),
    "validating": frozenset({"initiating", "blocked_compliance", "queued", "cancelled"}),
    "initiating": frozenset({"ringing", "failed", "cancelled"}),
    "ringing": frozenset({"answered", "no_answer", "busy", "failed", "cancelled"}),
    "answered": frozenset({"in_progress", "completed", "failed"}),
    "in_progress": frozenset({"completed", "failed"}),
}


@dataclass(frozen=True)
class Outcome:
    applied: bool
    previous: str
    current: str
    reason: str = ""  # why it was ignored, when it was


def decide(current: str, target: str, source: Source) -> tuple[bool, str]:
    """(apply?, why not). Pure: the table plus the ordering rule."""
    if target not in RANK:
        raise ValueError(f"unknown call status {target!r}")
    if current in TERMINAL:
        return False, "call already ended"
    if target in ALLOWED.get(current, frozenset()):
        return True, ""
    if RANK[target] < RANK[current]:
        return False, "out of order (older state)"
    if source in ("provider", "reconciler") and RANK[target] > RANK[current]:
        # A provider fact (a webhook, or the provider's API read by the reconciler): the
        # skipped states are implied.
        return True, ""
    return False, f"{current} -> {target} is not allowed for {source}"


async def apply_transition(
    session: AsyncSession,
    call: Call | uuid.UUID,
    to_status: str,
    *,
    source: Source,
    reason: str = "",
    occurred_at: datetime | None = None,
) -> Outcome:
    """Move a call to `to_status` in the caller's transaction (row-locked). Same state is a
    no-op; a refused event is still recorded, flagged `ignored`, for the timeline."""
    when = occurred_at or datetime.now(UTC)
    call_id = call.id if isinstance(call, Call) else call
    row = (
        await session.execute(
            select(Call)
            .where(Call.id == call_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    previous = row.status
    if to_status == previous:
        return Outcome(applied=False, previous=previous, current=previous, reason="no change")
    ok, why = decide(previous, to_status, source)
    session.add(
        CallEvent(
            organization_id=row.organization_id,
            call_id=row.id,
            from_status=previous,
            to_status=to_status,
            source=source,
            reason=(reason if ok else f"ignored: {why}. {reason}".strip())[:300],
            ignored=not ok,
            occurred_at=when,
        )
    )
    if not ok:
        return Outcome(applied=False, previous=previous, current=previous, reason=why)
    row.status = to_status
    if to_status == "initiating":
        row.dispatched_at = when
    elif to_status == "answered":
        row.answered_at = when
    if to_status in TERMINAL:
        row.ended_at = when
        row.outcome = row.outcome or to_status
        if row.answered_at is not None:
            row.duration_s = max(0, int((when - row.answered_at).total_seconds()))
        # Phase 7: every ended call is analysed (analysis/service.py), queued in this same
        # transaction so no ended call is ever missed.
        await session.execute(
            pg_insert(AnalysisQueue)
            .values(call_id=row.id, organization_id=row.organization_id, due_at=when, attempts=0)
            .on_conflict_do_nothing()
        )
        # Phase 9: outbound event (webhooks, integrations) for calls that were dialled, and
        # for incoming calls (never dialled by us).
        if row.dispatched_at is not None or row.direction == "inbound":
            await emit(
                session, row.organization_id, "call.completed", {"call_id": str(row.id)}, now=when
            )
            if row.direction == "outbound" and to_status in ("no_answer", "busy"):
                await emit(
                    session, row.organization_id, "call.missed", {"call_id": str(row.id)}, now=when
                )
    mark_changed(session, row.campaign_id)  # Phase 8 live view, published after commit
    return Outcome(applied=True, previous=previous, current=to_status)
