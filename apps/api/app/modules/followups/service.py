"""Follow-up work (Phase 8): list, assign, prioritise, schedule a callback.

A callback is a new queued call on the same campaign contact, due at the chosen time. It goes
through the campaign dispatcher like any other attempt, so the compliance gate (consent, DND,
suppression, KYC, number series) and the calling window are checked again when it is dialled;
outside the window the dispatcher simply waits for the window to open. A finished campaign is
reopened (status running) for the callback and completes again once it has been made.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.agents.models import Agent
from app.modules.calls.models import Call
from app.modules.campaigns.models import Campaign, CampaignContact, DispatchRegistry
from app.modules.contacts.models import Contact
from app.modules.conversations.models import FollowUpTask
from app.modules.members.models import OrganizationMember

OPEN_CAMPAIGN = ("running", "paused", "scheduled", "completed")
MAX_AHEAD = timedelta(days=30)


async def check_assignee(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> None:
    member = await session.scalar(
        select(OrganizationMember.id).where(
            OrganizationMember.organization_id == org_id, OrganizationMember.user_id == user_id
        )
    )
    if member is None:
        raise AppError("not_a_member", "That person is not a member of this organization.", 422)


async def schedule_callback(  # noqa: PLR0912  (one refusal per reason)
    session: AsyncSession,
    task: FollowUpTask,
    at: datetime,
    *,
    now: datetime | None = None,
) -> Call:
    """Queue (or move) the callback call for this follow-up. Raises AppError with a reason the
    UI can show when a callback isn't possible."""
    when_now = now or datetime.now(UTC)
    if at.tzinfo is None:
        raise AppError("invalid_time", "Give the callback time with a time zone.", 422)
    if at < when_now - timedelta(minutes=1) or at > when_now + MAX_AHEAD:
        raise AppError("invalid_time", "Pick a time from now up to 30 days ahead.", 422)
    if task.status != "open":
        raise AppError("followup_closed", "This follow-up is already closed.", 409)
    source = await session.get(Call, task.call_id) if task.call_id else None
    if source is not None and source.direction == "inbound":
        raise AppError(
            "callback_needs_campaign",
            "Incoming calls can't be called back automatically yet. "
            "Call the person back yourself, or add them to a campaign.",
            422,
        )
    if source is None or source.campaign_contact_id is None or source.campaign_id is None:
        raise AppError(
            "callback_needs_campaign",
            "Only calls from a campaign can be called back automatically. "
            "Use a test call for test numbers.",
            422,
        )
    if source.to_e164 is None:
        raise AppError("contact_erased", "The contact was erased; it can't be called.", 409)
    contact = await session.get(Contact, source.contact_id) if source.contact_id else None
    if contact is not None and contact.deleted_at is not None:
        raise AppError(
            "contact_deleted",
            "This contact was deleted, so no call can be placed. Add the contact again first.",
            409,
        )
    campaign = await session.get(Campaign, source.campaign_id, with_for_update=True)
    if campaign is None or campaign.status not in OPEN_CAMPAIGN:
        raise AppError(
            "campaign_closed",
            "The campaign was stopped, so it can't place calls. Start a new campaign instead.",
            409,
        )
    agent = await session.get(Agent, campaign.agent_id)
    if agent is None or agent.deleted_at is not None:
        raise AppError(
            "agent_deleted",
            "The agent of this campaign was deleted. Call the person yourself, or start a new "
            "campaign with another agent.",
            409,
        )
    job = await session.get(CampaignContact, source.campaign_contact_id, with_for_update=True)
    assert job is not None  # noqa: S101  (FK)

    existing = await session.get(Call, task.callback_call_id) if task.callback_call_id else None
    if existing is not None and existing.status == "queued":
        call = existing  # move the time only
    else:
        if job.status in ("queued", "active"):
            raise AppError(
                "already_queued", "This contact already has a call waiting in the campaign.", 409
            )
        attempt = int(
            await session.scalar(
                select(func.max(Call.attempt_no)).where(Call.campaign_contact_id == job.id)
            )
            or 0
        )
        call = Call(
            organization_id=source.organization_id,
            campaign_id=campaign.id,
            campaign_contact_id=job.id,
            contact_id=source.contact_id,
            agent_version_id=campaign.agent_version_id,
            phone_number_id=source.phone_number_id,
            attempt_no=attempt + 1,
            provider=source.provider,
            from_e164=source.from_e164,
            to_e164=source.to_e164,
            status="queued",
            idempotency_key=f"callback:{task.id}:{attempt + 1}",
            queued_at=when_now,
        )
        session.add(call)
        await session.flush()
    job.status = "queued"
    job.next_attempt_at = at
    job.updated_at = when_now
    if campaign.status == "completed":
        campaign.status, campaign.completed_at = "running", None
    campaign.updated_at = when_now
    await session.execute(
        insert(DispatchRegistry)
        .values(campaign_id=campaign.id, organization_id=campaign.organization_id)
        .on_conflict_do_nothing()
    )
    task.callback_at = at
    task.callback_call_id = call.id
    task.due_at = task.due_at or at
    task.updated_at = when_now
    return call
