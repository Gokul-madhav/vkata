"""The booking calendar: opening hours, free slots, and booking without double-booking.

Every date and time a person or the agent handles is in the organization's time zone; the
database holds UTC. Free slots are worked out on request from the opening hours minus the
bookings, so the agent always sees the calendar as it is now. Every booking takes a
per-organization lock and re-checks, so two callers can't get the same slot.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.appointments.models import Appointment
from app.modules.calls.models import Call
from app.modules.contacts.models import Contact
from app.modules.integrations.events import emit
from app.modules.organizations.models import Organization

SETTINGS_KEY = "calendar"
NOTE_DAYS = 8  # a written test sees today and a week more
MAX_SPOKEN_DAYS = 3  # days with openings offered to a caller at once
HHMM = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class DayHours(BaseModel):
    model_config = ConfigDict(extra="forbid")
    open: bool = True
    start: HHMM = "09:00"
    end: HHMM = "18:00"

    @model_validator(mode="after")
    def _order(self) -> DayHours:
        if self.open and self.start >= self.end:
            raise ValueError("Closing time must be after opening time")
        return self


def _default_hours() -> list[DayHours]:
    return [DayHours(open=d != 6) for d in range(7)]  # Monday first; Sunday closed


class CalendarSettings(BaseModel):
    """`agent_booking` off: the agent takes the request and a person confirms (a follow-up)."""

    model_config = ConfigDict(extra="forbid")
    agent_booking: bool = True
    hours: list[DayHours] = Field(default_factory=_default_hours, min_length=7, max_length=7)
    slot_minutes: int = Field(default=30, ge=10, le=240)
    capacity: int = Field(default=1, ge=1, le=50)  # bookings allowed at the same time
    notice_minutes: int = Field(default=60, ge=0, le=10_080)
    max_days_ahead: int = Field(default=30, ge=1, le=90)
    email_bookings: bool = True  # tell the owner and managers about online bookings
    # Shown to customers on the booking page and after they book; "" = not shown.
    public_phone: str = Field(default="", max_length=20, pattern=r"^(?:\+?[0-9][0-9 ()-]{5,18})?$")
    public_address: str = Field(default="", max_length=200)

    @field_validator("public_phone", "public_address", mode="before")
    @classmethod
    def _one_line(cls, v: object) -> object:
        return " ".join(v.replace("\x00", "").split()) if isinstance(v, str) else v


class DaySlots(BaseModel):
    date: dt.date
    label: str  # "Saturday 20 December"
    times: list[str]  # "HH:MM", organization time


class Booked(BaseModel):
    """What the agent is told after trying to book."""

    booked: bool
    appointment_id: uuid.UUID | None = None
    when: str = ""
    free: list[DaySlots] = []


def settings_of(org: Organization) -> CalendarSettings:
    try:
        return CalendarSettings.model_validate((org.settings or {}).get(SETTINGS_KEY) or {})
    except ValidationError:
        return CalendarSettings()


async def load_org(session: AsyncSession, org_id: uuid.UUID) -> Organization:
    org = await session.get(Organization, org_id)
    if org is None:
        raise AppError("org_not_found", "Organization not found", 404)
    return org


def day_label(d: dt.date) -> str:
    return f"{d:%A} {d.day} {d:%B}"


def spoken(at: datetime) -> str:
    return f"{day_label(at.date())}, {at.hour % 12 or 12}:{at:%M %p}"


def today_note(org: Organization, now: datetime | None = None) -> str:
    """Added to the agent's prompt: without it "tomorrow" can't become a date."""
    d = (now or datetime.now(UTC)).astimezone(ZoneInfo(org.timezone)).date()
    return f"\n\n## Today\nToday is {day_label(d)} {d.year} ({d.isoformat()})."


async def calendar_note(
    session: AsyncSession, org: Organization, now: datetime | None = None
) -> str:
    """For the written test, which has no tools: the real free times. Nothing is booked."""
    if not settings_of(org).agent_booking:
        return today_note(org, now) + (
            "\n\n## Calendar\nYou can't see the calendar. Ask which day and time suits them and "
            "say the team will confirm."
        )
    today = (now or datetime.now(UTC)).astimezone(ZoneInfo(org.timezone)).date()
    days = await free_slots(session, org, today, today + timedelta(days=NOTE_DAYS - 1), now=now)
    lines = [f"- {d.label}: {', '.join(d.times) or 'nothing free'}" for d in days]
    return today_note(org, now) + (
        "\n\n## Calendar\nFree times to book, from the business's live calendar. They count more "
        "than opening hours written anywhere else. Offer and agree only to these; for any other "
        "time say it is not free and offer the nearest one. Name two or three at most.\n"
        + "\n".join(lines)
    )


def local(org: Organization, day: dt.date, hhmm: str) -> datetime:
    return datetime.combine(day, time.fromisoformat(hhmm), ZoneInfo(org.timezone))


async def _overlapping(
    session: AsyncSession, org_id: uuid.UUID, start: datetime, end: datetime
) -> Sequence[Appointment]:
    return (
        await session.scalars(
            select(Appointment).where(
                Appointment.organization_id == org_id,
                Appointment.status != "cancelled",
                Appointment.starts_at < end,
                Appointment.ends_at > start,
            )
        )
    ).all()


def _is_free(
    busy: Sequence[Appointment],
    start: datetime,
    end: datetime,
    capacity: int,
    ignore: uuid.UUID | None,
) -> bool:
    hits = [b for b in busy if b.id != ignore and b.starts_at < end and b.ends_at > start]
    return not any(b.kind == "blocked" for b in hits) and len(hits) < capacity


async def free_slots(
    session: AsyncSession,
    org: Organization,
    first: dt.date,
    last: dt.date,
    *,
    ignore: uuid.UUID | None = None,
    now: datetime | None = None,
) -> list[DaySlots]:
    """Every day from `first` to `last` with the times that can be booked right now."""
    cfg, zone = settings_of(org), ZoneInfo(org.timezone)
    at = now or datetime.now(UTC)
    earliest = at + timedelta(minutes=cfg.notice_minutes)
    latest_day = at.astimezone(zone).date() + timedelta(days=cfg.max_days_ahead)
    busy = await _overlapping(
        session,
        org.id,
        datetime.combine(first, time.min, zone),
        datetime.combine(last + timedelta(days=1), time.min, zone),
    )
    step = timedelta(minutes=cfg.slot_minutes)
    out = []
    day = first
    while day <= last:
        hours = cfg.hours[day.weekday()]
        times: list[str] = []
        if hours.open and day <= latest_day:
            t, close = local(org, day, hours.start), local(org, day, hours.end)
            while t + step <= close:
                if t >= earliest and _is_free(busy, t, t + step, cfg.capacity, ignore):
                    times.append(f"{t:%H:%M}")
                t += step
        out.append(DaySlots(date=day, label=day_label(day), times=times))
        day += timedelta(days=1)
    return out


async def openings(
    session: AsyncSession,
    org: Organization,
    day: dt.date | None,
    *,
    ignore: uuid.UUID | None = None,
    now: datetime | None = None,
) -> list[DaySlots]:
    """For the agent: the day asked for, or the next days with free times when that day is
    full, closed, past or not given."""
    at = now or datetime.now(UTC)
    today = at.astimezone(ZoneInfo(org.timezone)).date()
    horizon = today + timedelta(days=settings_of(org).max_days_ahead)
    start = day if day and today <= day <= horizon else today
    found = await free_slots(session, org, start, horizon, ignore=ignore, now=at)
    days = [d for d in found if d.times]
    if days and days[0].date == day:
        return days[:1]
    return days[:MAX_SPOKEN_DAYS]


async def announce(
    session: AsyncSession, a: Appointment, *, new: bool = False, moved: bool = False
) -> None:
    """Tell webhooks and connected apps (Google Calendar, WhatsApp) about a booking."""
    if a.kind != "appointment":
        return
    refs = {"appointment_id": str(a.id), "moved": moved}
    if a.call_id:
        refs["call_id"] = str(a.call_id)
    event = "appointment.booked" if new else "appointment.updated"
    await emit(session, a.organization_id, event, refs)


async def lock(session: AsyncSession, org_id: uuid.UUID) -> None:
    """One booking at a time per organization, until the transaction ends."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"calendar:{org_id}"}
    )


async def check_free(
    session: AsyncSession,
    org: Organization,
    start: datetime,
    end: datetime,
    *,
    ignore: uuid.UUID | None = None,
) -> None:
    """For bookings by hand: any hour is allowed, but not a full or blocked one. Hold `lock`."""
    busy = await _overlapping(session, org.id, start, end)
    if not _is_free(busy, start, end, settings_of(org).capacity, ignore):
        raise AppError("slot_taken", "That time is already booked or blocked.", 409)


async def book_for_call(
    session: AsyncSession,
    org: Organization,
    call: Call,
    day: dt.date,
    hhmm: str,
    *,
    name: str = "",
    details: str = "",
    now: datetime | None = None,
) -> Booked:
    """The agent books a free slot for the person on this call. One booking per call: booking
    again moves it, so a retry after a timeout or a change of mind never makes two."""
    await lock(session, org.id)
    current = await session.scalar(
        select(Appointment)
        .where(
            Appointment.organization_id == org.id,
            Appointment.call_id == call.id,
            Appointment.source == "voice_agent",
            Appointment.status == "booked",
        )
        .order_by(Appointment.created_at.desc())
        .limit(1)
    )
    start = local(org, day, hhmm)
    new, moved = current is None, False
    if current is None or current.starts_at != start:
        ignore = current.id if current else None
        slots = await free_slots(session, org, day, day, ignore=ignore, now=now)
        if hhmm not in slots[0].times:
            free = await openings(session, org, day, ignore=ignore, now=now)
            return Booked(booked=False, free=free)
        end = start + timedelta(minutes=settings_of(org).slot_minutes)
        if current is None:
            contact = await session.get(Contact, call.contact_id) if call.contact_id else None
            current = Appointment(
                id=uuid.uuid4(),
                organization_id=org.id,
                kind="appointment",
                status="booked",
                source="voice_agent",
                name=(contact.name if contact else "")[:120],
                phone_e164=call.to_e164,  # the other person, for incoming calls too
                details="",
                notes="",
                call_id=call.id,
                contact_id=call.contact_id,
            )
            session.add(current)
        current.starts_at, current.ends_at = start, end
        moved = not new
    edited = (name or current.name, details or current.details) != (current.name, current.details)
    current.name = name or current.name
    current.details = details or current.details
    current.updated_at = datetime.now(UTC)
    await session.flush()
    if new or moved or edited:  # a repeated request changes nothing, so nobody is told twice
        await announce(session, current, new=new, moved=moved)
    return Booked(booked=True, appointment_id=current.id, when=spoken(start))


async def contact_for_phone(
    session: AsyncSession, org_id: uuid.UUID, phone: str | None
) -> uuid.UUID | None:
    if phone is None:
        return None
    found: uuid.UUID | None = await session.scalar(
        select(Contact.id).where(
            Contact.organization_id == org_id,
            Contact.phone_e164 == phone,
            Contact.deleted_at.is_(None),
        )
    )
    return found


async def save_settings(
    session: AsyncSession, org_id: uuid.UUID, body: CalendarSettings
) -> CalendarSettings:
    """Returns the settings as they were."""
    org = await session.get(Organization, org_id, with_for_update=True, populate_existing=True)
    if org is None:
        raise AppError("org_not_found", "Organization not found", 404)
    before = settings_of(org)
    org.settings = {**(org.settings or {}), SETTINGS_KEY: body.model_dump(mode="json")}
    return before
