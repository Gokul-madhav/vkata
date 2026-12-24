"""Loads gate inputs from the database and runs the compliance gate for campaigns: the
campaign-level check (start/schedule), per-contact checks (preflight, every dial), and the next
time a time-blocked contact may be called."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import ApiSettings
from app.modules.agents.models import Agent, AgentVersion
from app.modules.campaigns.models import Campaign
from app.modules.compliance import gate
from app.modules.compliance.dnd import DndChecker
from app.modules.compliance.models import PhoneNumber
from app.modules.compliance.service import gate_number, gate_profile, get_profile, policy
from app.modules.contacts.models import Contact
from app.modules.contacts.service import consents_for, suppressed_phones

TIME_REASONS = frozenset({gate.Reason.outside_calling_window, gate.Reason.not_a_calling_day})
CONTACT_REASONS = frozenset(
    {
        gate.Reason.contact_not_active,
        gate.Reason.suppressed,
        gate.Reason.dnd_unverified,
        gate.Reason.dnd_blocked,
        gate.Reason.consent_missing,
        gate.Reason.consent_not_dlt_registered,
        gate.Reason.invalid_timezone,
        *TIME_REASONS,
    }
)
STEP = timedelta(minutes=15)
HORIZON = timedelta(days=8)


def gate_campaign(c: Campaign, *, agent_deleted: bool = False) -> gate.Campaign:
    return gate.Campaign(
        call_category=c.call_category,  # type: ignore[arg-type]
        content_category=c.content_category,
        window_start=c.window_start,
        window_end=c.window_end,
        weekdays=tuple(c.weekdays),
        agent_deleted=agent_deleted,
    )


class Inputs:
    """Everything the gate needs about the org and the campaign, loaded once per pass."""

    def __init__(
        self,
        campaign: Campaign,
        number: PhoneNumber | None,
        profile: gate.Profile | None,
        policy: gate.Policy,
        *,
        agent_deleted: bool = False,
    ) -> None:
        self.campaign = campaign
        self.number_row = number
        self.gate_campaign = gate_campaign(campaign, agent_deleted=agent_deleted)
        self.number = gate_number(number)
        self.profile = profile
        self.policy = policy

    def check(self, contact: gate.Contact, now: datetime) -> gate.GateResult:
        return gate.is_callable(
            contact=contact,
            campaign=self.gate_campaign,
            number=self.number,
            profile=self.profile,
            policy=self.policy,
            now=now,
        )

    def campaign_reasons(self, now: datetime) -> list[gate.Reason]:
        """Reasons that block every contact: org, number and campaign set-up. Checked with an
        ideal contact so only campaign-level problems remain."""
        ideal = gate.Contact(
            timezone=self.campaign.timezone,
            consents=(
                gate.Consent(
                    purpose=self.campaign.call_category,
                    captured_at=now - timedelta(seconds=1),
                    expires_at=now + timedelta(days=1),
                    dlt_registered=True,
                ),
            ),
            dnd="clear",
        )
        reasons = [r for r in self.check(ideal, now).reasons if r not in CONTACT_REASONS]
        start, end = gate.effective_window(
            self.gate_campaign, self.profile or gate.Profile(), self.policy
        )
        if start >= end:
            reasons.append(gate.Reason.outside_calling_window)  # no time is ever allowed
        return reasons

    def window(self) -> tuple[str, str]:
        start, end = gate.effective_window(
            self.gate_campaign, self.profile or gate.Profile(), self.policy
        )
        return start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")


async def load_inputs(session: AsyncSession, campaign: Campaign, settings: ApiSettings) -> Inputs:
    number = (
        await session.get(PhoneNumber, campaign.phone_number_id)
        if campaign.phone_number_id
        else None
    )
    profile = gate_profile(await get_profile(session, campaign.organization_id))
    agent = await session.get(Agent, campaign.agent_id)
    return Inputs(
        campaign,
        number,
        profile,
        policy(settings),
        agent_deleted=agent is None or agent.deleted_at is not None,
    )


async def gate_contacts(
    session: AsyncSession,
    organization_id: uuid.UUID,
    contacts: Sequence[Contact],
    campaign: Campaign,
    dnd: DndChecker,
) -> dict[uuid.UUID, gate.Contact]:
    """Gate view of each contact: consents, suppression, and (promotional only) DND. A deleted
    contact is never callable. Every campaign, retry, callback and lead call passes here."""
    consents = await consents_for(session, [c.id for c in contacts])
    blocked = await suppressed_phones(session, organization_id, (c.phone_e164 for c in contacts))
    out: dict[uuid.UUID, gate.Contact] = {}
    for c in contacts:
        status: gate.DndStatus = "clear"
        if campaign.call_category == "promotional":
            status = (
                await dnd.check(c.phone_e164, campaign.content_category)
                if c.phone_e164
                else "unknown"
            )
        out[c.id] = gate.Contact(
            status="deleted" if c.deleted_at else c.status if c.phone_e164 else "erased",
            timezone=c.timezone,
            suppressed=c.phone_e164 in blocked,
            consents=tuple(
                gate.Consent(
                    purpose=r.purpose,
                    captured_at=r.captured_at,
                    expires_at=r.expires_at,
                    revoked_at=r.revoked_at,
                    dlt_registered=r.dlt_registered,
                )
                for r in consents.get(c.id, [])
            ),
            dnd=status,
        )
    return out


def next_allowed_at(inputs: Inputs, contact: gate.Contact, now: datetime) -> datetime | None:
    """The first 15-minute boundary within 8 days at which only the time rules changed to
    allow the call, or None if the windows never open."""
    t = now.replace(second=0, microsecond=0)
    t += timedelta(minutes=(15 - t.minute % 15) % 15 or 15)
    end = now + HORIZON
    while t <= end:
        reasons = set(inputs.check(contact, t).reasons)
        if not reasons & TIME_REASONS:
            return t
        t += STEP
    return None


async def published_version(session: AsyncSession, version_id: uuid.UUID) -> AgentVersion | None:
    return (
        await session.execute(select(AgentVersion).where(AgentVersion.id == version_id))
    ).scalar_one_or_none()


def utcnow() -> datetime:
    return datetime.now(UTC)
