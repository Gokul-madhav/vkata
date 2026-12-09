"""Call-level operations shared by contacts (opt-out, erasure) and campaigns (stop)."""

from __future__ import annotations

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.calls.models import Call
from app.modules.calls.state import Source, apply_transition
from app.modules.campaigns.models import CampaignContact


async def cancel_queued(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    reason: str,
    source: Source = "api",
    phone_e164: str | None = None,
    contact_id: uuid.UUID | None = None,
    campaign_id: uuid.UUID | None = None,
) -> int:
    """Cancel calls still waiting to dial, and their jobs. Calls a dispatcher holds right now
    (row-locked) are skipped: the dispatcher re-runs the gate and sees the same change."""
    if phone_e164 is None and contact_id is None and campaign_id is None:
        raise ValueError("cancel_queued needs a filter")
    stmt = select(Call).where(Call.organization_id == organization_id, Call.status == "queued")
    if phone_e164 is not None:
        stmt = stmt.where(Call.to_e164 == phone_e164)
    if contact_id is not None:
        stmt = stmt.where(Call.contact_id == contact_id)
    if campaign_id is not None:
        stmt = stmt.where(Call.campaign_id == campaign_id)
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
