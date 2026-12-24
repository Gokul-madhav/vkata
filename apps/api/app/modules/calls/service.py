"""Call-level operations shared by contacts (opt-out, erasure) and campaigns (stop)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import String, cast, func, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.calls.models import Call
from app.modules.calls.state import Source, apply_transition
from app.modules.campaigns.models import CampaignContact
from app.modules.instant.models import InstantLead

# Per number, retries included: a stranger filling in a lead page must not be able to make us
# ring someone all day.
MAX_LEAD_CALLS_PER_DAY = 3


async def lead_calls_today(
    session: AsyncSession, organization_id: uuid.UUID, phone_e164: str, at: datetime
) -> int:
    """Calls to this number from instant leads in the last 24 hours (waiting ones too). The
    business's own "Try it" calls and calls that never rang do not count."""
    lead_key = literal("lead:") + cast(InstantLead.id, String)
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Call)
            .join(InstantLead, func.split_part(Call.idempotency_key, "#", 1) == lead_key)
            .where(
                Call.organization_id == organization_id,
                Call.to_e164 == phone_e164,
                Call.queued_at > at - timedelta(days=1),
                Call.status.not_in(("cancelled", "blocked_compliance")),
                func.coalesce(Call.error["not_dialled"].astext, "") != "true",
                InstantLead.organization_id == organization_id,
                InstantLead.phone_e164 == phone_e164,
                InstantLead.source != "test",
            )
        )
        or 0
    )


async def cancel_queued(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    reason: str,
    source: Source = "api",
    phone_e164: str | None = None,
    contact_id: uuid.UUID | None = None,
    campaign_id: uuid.UUID | None = None,
    call_id: uuid.UUID | None = None,
) -> int:
    """Cancel calls still waiting to dial, and their jobs. Calls a dispatcher holds right now
    (row-locked) are skipped: the dispatcher re-runs the gate and sees the same change."""
    if all(x is None for x in (phone_e164, contact_id, campaign_id, call_id)):
        raise ValueError("cancel_queued needs a filter")
    stmt = select(Call).where(Call.organization_id == organization_id, Call.status == "queued")
    if phone_e164 is not None:
        stmt = stmt.where(Call.to_e164 == phone_e164)
    if contact_id is not None:
        stmt = stmt.where(Call.contact_id == contact_id)
    if campaign_id is not None:
        stmt = stmt.where(Call.campaign_id == campaign_id)
    if call_id is not None:
        stmt = stmt.where(Call.id == call_id)
    calls = list((await session.execute(stmt.with_for_update(skip_locked=True))).scalars())
    for call in calls:
        await apply_transition(session, call, "cancelled", source=source, reason=reason)
    job_ids = [c.campaign_contact_id for c in calls if c.campaign_contact_id is not None]
    if job_ids:
        await session.execute(
            update(CampaignContact)
            .where(CampaignContact.id.in_(job_ids), CampaignContact.status == "queued")
            .values(status="cancelled", last_outcome="cancelled", next_attempt_at=None)
        )
    return len(calls)
