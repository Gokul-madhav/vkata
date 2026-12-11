"""Repair pass (beat `telephony.repair`, every few minutes): finds work whose Celery message
was lost (Redis restart, a failed enqueue, a task that crashed) and hands it back to the normal
code paths. Per organization, under its tenant context, like the dispatcher (no RLS bypass).

1. Stored, signed provider callbacks never processed -> processed now (`process_webhook`,
   idempotent).
2. Recordings waiting to be copied (`pending`) that nobody touched for a long time -> the copy
   task is enqueued again.
3. Calls in flight that have no concurrency slot (so the reconciler, which finds calls through
   `call_slots`, can't see them) -> an already-expired slot is added: it counts for no capacity,
   and the reconciler then settles the call with the provider.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import ApiSettings
from app.modules.calls.models import Call, CallWebhookEvent, Recording
from app.modules.campaigns.models import CallSlot
from app.modules.telephony.processing import FETCH_RECORDING, FollowUp, process_webhook

WEBHOOK_GRACE = timedelta(minutes=2)
RECORDING_STALE = timedelta(hours=2)  # longer than every backoff of the copy task together
DISPATCHED_STATES = ("initiating", "ringing", "answered", "in_progress")
BATCH = 200


@dataclass
class RepairStats:
    webhooks: int = 0
    recordings: int = 0
    orphan_calls: int = 0
    follow: list[FollowUp] = field(default_factory=list)


async def unprocessed_webhooks(s: AsyncSession, now: datetime) -> list[uuid.UUID]:
    return list(
        (
            await s.execute(
                select(CallWebhookEvent.id)
                .where(
                    CallWebhookEvent.processed_at.is_(None),
                    CallWebhookEvent.signature_valid.is_(True),
                    CallWebhookEvent.received_at < now - WEBHOOK_GRACE,
                )
                .order_by(CallWebhookEvent.received_at)
                .limit(BATCH)
            )
        ).scalars()
    )


async def repair_webhook(
    s: AsyncSession, settings: ApiSettings, event_id: uuid.UUID, stats: RepairStats
) -> None:
    """One stored callback, in the caller's transaction (caller commits)."""
    stats.follow += await process_webhook(s, settings, event_id)
    stats.webhooks += 1


async def stale_recordings_and_orphans(
    s: AsyncSession, settings: ApiSettings, org_id: uuid.UUID, now: datetime, stats: RepairStats
) -> None:
    """Steps 2 and 3, in the caller's transaction (caller commits)."""
    stale = (
        await s.execute(
            select(Recording.id)
            .where(Recording.status == "pending", Recording.updated_at < now - RECORDING_STALE)
            .limit(BATCH)
        )
    ).scalars()
    for rec_id in stale:
        stats.follow.append(FollowUp(FETCH_RECORDING, (str(org_id), str(rec_id))))
        stats.recordings += 1

    lost_after = timedelta(seconds=settings.reconcile_lost_after_s)
    orphans = (
        await s.execute(
            select(Call)
            .outerjoin(CallSlot, CallSlot.call_id == Call.id)
            .where(
                Call.status.in_(DISPATCHED_STATES),
                Call.dispatched_at < now - lost_after,
                CallSlot.call_id.is_(None),
            )
            .limit(BATCH)
        )
    ).scalars()
    for call in orphans:
        s.add(
            CallSlot(
                call_id=call.id,
                organization_id=call.organization_id,
                campaign_id=call.campaign_id,
                provider=call.provider,
                acquired_at=call.dispatched_at or now,
                expires_at=now - timedelta(seconds=1),  # counts for no capacity
            )
        )
        stats.orphan_calls += 1
