"""Event bodies (Phase 9), built from the database when a delivery is sent.

Envelope (every event):
    {"id": event id, "type": "call.completed", "created_at": ISO time,
     "organization_id": ..., "data": {...}}

`data` by event:
- call.completed: the call (status, times, duration, end reason) with contact, campaign, agent.
- call.analyzed: the same call plus `analysis` (displayed values: a correction wins).
- followup.created: the follow-up with its call and contact.
- call.missed: the call (no answer or busy). lead.interested: the call plus `analysis`.
- information.requested: the follow-up, with the caller's phone and the agent.
- appointment.booked / appointment.updated: the booking as it is now.
- webhook.test: {"message": ...}

The phone number and contact name are the organization's own data going to its own endpoint;
after an erasure they are null (the rows are already blanked).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agents.models import Agent, AgentVersion
from app.modules.analysis.models import CallAnalysis
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import spoken
from app.modules.calls.models import Call
from app.modules.campaigns.models import Campaign
from app.modules.contacts.models import Contact
from app.modules.conversations.models import FollowUpTask
from app.modules.integrations.models import OutboundDelivery
from app.modules.organizations.models import Organization


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


async def _contact(session: AsyncSession, contact_id: uuid.UUID | None) -> dict[str, Any] | None:
    if contact_id is None:
        return None
    c = await session.get(Contact, contact_id)
    if c is None or c.status == "erased":
        return {"id": str(contact_id), "name": None, "phone": None, "erased": True}
    return {"id": str(c.id), "name": c.name or None, "phone": c.phone_e164, "erased": False}


async def call_data(session: AsyncSession, call_id: uuid.UUID) -> dict[str, Any] | None:
    call = await session.get(Call, call_id)
    if call is None:
        return None
    campaign = await session.get(Campaign, call.campaign_id) if call.campaign_id else None
    version = await session.get(AgentVersion, call.agent_version_id)
    agent = await session.get(Agent, version.agent_id) if version else None
    return {
        "id": str(call.id),
        "status": call.status,
        "to": call.to_e164,
        "from": call.from_e164,
        "contact": await _contact(session, call.contact_id),
        "campaign": {"id": str(campaign.id), "name": campaign.name} if campaign else None,
        "agent": (
            {"id": str(agent.id), "name": agent.name, "version": version.version_no}
            if agent and version
            else None
        ),
        "test_call": call.campaign_id is None,
        "queued_at": _iso(call.queued_at),
        "answered_at": _iso(call.answered_at),
        "ended_at": _iso(call.ended_at),
        "duration_s": call.duration_s,
        "billed_duration_s": call.billed_duration_s,
        "end_reason": call.end_reason,
        "hangup_cause": call.hangup_cause,
    }


async def analysis_data(session: AsyncSession, call_id: uuid.UUID) -> dict[str, Any] | None:
    row = await session.scalar(select(CallAnalysis).where(CallAnalysis.call_id == call_id))
    if row is None or row.status != "done":
        return None
    return {
        "outcome": row.outcome,
        "buying_intent": row.buying_intent,
        "sentiment": row.sentiment,
        "satisfaction_score": row.satisfaction_score,
        "engagement": row.engagement,
        "qualification": row.qualification,
        "next_action": row.next_action,
        "summary": row.summary,
        "source": row.source,
        "analysed_at": _iso(row.analysed_at),
    }


async def followup_data(session: AsyncSession, task_id: uuid.UUID) -> dict[str, Any] | None:
    t = await session.get(FollowUpTask, task_id)
    if t is None:
        return None
    return {
        "id": str(t.id),
        "kind": t.kind,
        "status": t.status,
        "details": t.details,
        "requested_time": t.requested_time,
        "due_at": _iso(t.due_at),
        "source": t.source,
        "call_id": str(t.call_id) if t.call_id else None,
        "contact": await _contact(session, t.contact_id),
        "created_at": _iso(t.created_at),
    }


async def information_data(
    session: AsyncSession, task_id: uuid.UUID, call_id: uuid.UUID
) -> dict[str, Any] | None:
    data = await followup_data(session, task_id)
    call = await call_data(session, call_id)
    if data is None or call is None:
        return None
    return {**data, "phone": call["to"], "agent": call["agent"]}


async def appointment_data(session: AsyncSession, booking_id: uuid.UUID) -> dict[str, Any] | None:
    a = await session.get(Appointment, booking_id)
    org = await session.get(Organization, a.organization_id) if a else None
    if a is None or org is None:
        return None
    zone = ZoneInfo(org.timezone)
    start = a.starts_at.astimezone(zone)
    erased = a.name == "[erased]"
    return {
        "id": str(a.id),
        "status": a.status,
        "source": a.source,
        "name": None if erased else a.name or None,
        "phone": a.phone_e164,
        "details": a.details,
        "starts_at": start.isoformat(),
        "ends_at": a.ends_at.astimezone(zone).isoformat(),
        "timezone": org.timezone,
        "when": spoken(start),
        "call_id": str(a.call_id) if a.call_id else None,
        "erased": erased,
    }


async def build(session: AsyncSession, d: OutboundDelivery) -> dict[str, Any]:
    refs = d.payload or {}
    data: dict[str, Any] | None
    if d.event_type in ("call.completed", "call.analyzed", "call.missed", "lead.interested"):
        data = await call_data(session, uuid.UUID(refs["call_id"]))
        if data is not None and d.event_type in ("call.analyzed", "lead.interested"):
            data["analysis"] = await analysis_data(session, uuid.UUID(refs["call_id"]))
    elif d.event_type == "followup.created":
        data = await followup_data(session, uuid.UUID(refs["followup_id"]))
    elif d.event_type == "information.requested":
        data = await information_data(
            session, uuid.UUID(refs["followup_id"]), uuid.UUID(refs["call_id"])
        )
    elif d.event_type in ("appointment.booked", "appointment.updated"):
        data = await appointment_data(session, uuid.UUID(refs["appointment_id"]))
    else:
        data = {"message": "Test event from vkata. Your endpoint is reachable."}
    return {
        "id": str(d.event_id),
        "type": d.event_type,
        "created_at": d.created_at.isoformat(),
        "organization_id": str(d.organization_id),
        "data": data,
    }
