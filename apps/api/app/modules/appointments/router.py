"""Calendar API.

- GET   /calendar?from=&to=            viewer+: bookings between two dates, and the settings
- GET   /calendar/slots?day=           viewer+: free times on a day
- POST  /calendar/appointments         agent+: book by hand, or block time
- PATCH /calendar/appointments/{id}    agent+: move, edit, complete, no-show, cancel
- PUT   /calendar/settings             manager+: opening hours and slot rules
- GET   /calendar/link                 viewer+: the public booking link, if there is one
- PUT   /calendar/link                 manager+: switch it on or off, or give it a new address

Dates and times are in the organization's time zone, as `YYYY-MM-DD` and `HH:MM`.
"""

from __future__ import annotations

import datetime as dt
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from app.api.deps import Manager, OrgContext, SessionDep, SettingsDep, Viewer, require_role
from app.common.phones import InvalidPhone, normalize_in
from app.core.errors import AppError
from app.modules.appointments import booking_page, service
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import HHMM, CalendarSettings, DaySlots
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.instant.service import public_base
from app.modules.members.roles import Role
from app.modules.organizations.models import Organization

router = APIRouter(prefix="/calendar", tags=["calendar"])
AgentPlus = Annotated[OrgContext, Depends(require_role(Role.AGENT))]
MAX_RANGE_DAYS = 62

Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)]
Details = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Minutes = Annotated[int, Field(ge=5, le=1440)]
# Far-off dates would overflow date arithmetic.
Day = Annotated[dt.date, Field(ge=dt.date(2020, 1, 1), le=dt.date(2100, 1, 1))]


class AppointmentOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    source: str
    date: dt.date
    time: str
    minutes: int
    name: str
    phone: str | None
    details: str
    notes: str
    call_id: uuid.UUID | None
    contact_id: uuid.UUID | None


class CalendarOut(BaseModel):
    timezone: str
    today: dt.date
    settings: CalendarSettings
    items: list[AppointmentOut]


class AppointmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["appointment", "blocked"] = "appointment"
    date: Day
    time: HHMM
    minutes: Minutes | None = None  # None: the usual slot length
    name: Name = ""
    phone: Phone = ""
    details: Details = ""


class AppointmentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["booked", "completed", "no_show", "cancelled"] | None = None
    date: Day | None = None
    time: HHMM | None = None
    minutes: Minutes | None = None
    name: Name | None = None
    phone: Phone | None = None
    details: Details | None = None
    notes: Details | None = None


class BookingLinkOut(BaseModel):
    enabled: bool
    url: str | None  # None: never switched on


class BookingLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    new_address: bool = False


def _out(org: Organization, a: Appointment) -> AppointmentOut:
    start = a.starts_at.astimezone(ZoneInfo(org.timezone))
    return AppointmentOut(
        id=a.id,
        kind=a.kind,
        status=a.status,
        source=a.source,
        date=start.date(),
        time=f"{start:%H:%M}",
        minutes=int((a.ends_at - a.starts_at).total_seconds() // 60),
        name=a.name,
        phone=a.phone_e164,
        details=a.details,
        notes=a.notes,
        call_id=a.call_id,
        contact_id=a.contact_id,
    )


def _phone(raw: str) -> str | None:
    if not raw:
        return None
    try:
        return normalize_in(raw)
    except InvalidPhone as e:
        raise AppError("invalid_phone", str(e), 422) from e


def _need_name(kind: str, name: str) -> None:
    if kind == "appointment" and not name:
        raise AppError("name_required", "Add the name of the person.", 422)


def _not_past(start: datetime) -> None:
    if start < datetime.now(UTC):
        raise AppError("invalid_time", "Pick a time that has not passed yet.", 422)


@router.get("", response_model=CalendarOut)
async def get_calendar(
    ctx: Viewer,
    session: SessionDep,
    first: Annotated[Day, Query(alias="from")],
    last: Annotated[Day, Query(alias="to")],
) -> CalendarOut:
    if not timedelta(0) <= last - first <= timedelta(days=MAX_RANGE_DAYS):
        raise AppError("invalid_range", f"Ask for at most {MAX_RANGE_DAYS} days.", 422)
    org = await service.load_org(session, ctx.organization_id)
    zone = ZoneInfo(org.timezone)
    rows = await session.scalars(
        select(Appointment)
        .where(
            Appointment.organization_id == org.id,
            Appointment.starts_at >= datetime.combine(first, time.min, zone),
            Appointment.starts_at < datetime.combine(last + timedelta(days=1), time.min, zone),
        )
        .order_by(Appointment.starts_at, Appointment.id)
    )
    return CalendarOut(
        timezone=org.timezone,
        today=datetime.now(zone).date(),
        settings=service.settings_of(org),
        items=[_out(org, a) for a in rows],
    )


@router.get("/slots", response_model=DaySlots)
async def get_slots(ctx: Viewer, session: SessionDep, day: Annotated[Day, Query()]) -> DaySlots:
    org = await service.load_org(session, ctx.organization_id)
    return (await service.free_slots(session, org, day, day))[0]


@router.post("/appointments", response_model=AppointmentOut, status_code=201)
async def create_appointment(
    body: AppointmentIn, ctx: AgentPlus, session: SessionDep, request: Request
) -> AppointmentOut:
    _need_name(body.kind, body.name)
    phone = _phone(body.phone)
    org = await service.load_org(session, ctx.organization_id)
    start = service.local(org, body.date, body.time)
    end = start + timedelta(minutes=body.minutes or service.settings_of(org).slot_minutes)
    await service.lock(session, org.id)
    if body.kind == "appointment":  # time may be blocked around existing bookings
        _not_past(start)
        await service.check_free(session, org, start, end)
    a = Appointment(
        id=uuid.uuid4(),
        organization_id=org.id,
        kind=body.kind,
        status="booked",
        source="manual",
        starts_at=start,
        ends_at=end,
        name=body.name,
        phone_e164=phone,
        details=body.details,
        notes="",
        contact_id=await service.contact_for_phone(session, org.id, phone),
        created_by=ctx.user.id,
    )
    session.add(a)
    await session.flush()
    await service.announce(session, a, new=True)
    record(
        session,
        action=actions.APPOINTMENT_CREATED,
        entity_type="appointment",
        entity_id=a.id,
        organization_id=org.id,
        actor_user_id=ctx.user.id,
        after={"kind": a.kind, "starts_at": start.isoformat()},
        request=request,
    )
    await session.commit()
    return _out(org, a)


@router.patch("/appointments/{appointment_id}", response_model=AppointmentOut)
async def update_appointment(
    appointment_id: uuid.UUID,
    body: AppointmentPatch,
    ctx: AgentPlus,
    session: SessionDep,
    request: Request,
) -> AppointmentOut:
    org = await service.load_org(session, ctx.organization_id)
    await service.lock(session, org.id)
    a = await session.get(Appointment, appointment_id, with_for_update=True)
    if a is None or a.organization_id != org.id:
        raise AppError("appointment_not_found", "Booking not found", 404)
    before = {"status": a.status, "starts_at": a.starts_at.isoformat()}
    old = a.starts_at.astimezone(ZoneInfo(org.timezone))
    length = a.ends_at - a.starts_at
    if body.minutes is not None:
        length = timedelta(minutes=body.minutes)
    start = service.local(org, body.date or old.date(), body.time or f"{old:%H:%M}")
    end = start + length
    status = body.status or a.status
    if a.kind == "appointment":
        if start != a.starts_at:
            _not_past(start)
        changed = start != a.starts_at or end != a.ends_at or a.status == "cancelled"
        if changed and status != "cancelled":
            await service.check_free(session, org, start, end, ignore=a.id)
    moved = start != a.starts_at
    a.status, a.starts_at, a.ends_at = status, start, end
    if body.name is not None:
        _need_name(a.kind, body.name)
        a.name = body.name
    if body.phone is not None:
        phone = _phone(body.phone)
        if phone != a.phone_e164:
            a.phone_e164 = phone
            a.contact_id = await service.contact_for_phone(session, org.id, phone)
    if body.details is not None:
        a.details = body.details
    if body.notes is not None:
        a.notes = body.notes
    a.updated_at = datetime.now(UTC)
    await service.announce(session, a, moved=moved)
    record(
        session,
        action=actions.APPOINTMENT_UPDATED,
        entity_type="appointment",
        entity_id=a.id,
        organization_id=org.id,
        actor_user_id=ctx.user.id,
        before=before,
        after={"status": a.status, "starts_at": start.isoformat()},
        request=request,
    )
    await session.commit()
    return _out(org, a)


@router.put("/settings", response_model=CalendarSettings)
async def put_settings(
    body: CalendarSettings, ctx: Manager, session: SessionDep, request: Request
) -> CalendarSettings:
    before = await service.save_settings(session, ctx.organization_id, body)
    record(
        session,
        action=actions.CALENDAR_SETTINGS_UPDATED,
        entity_type="organization",
        entity_id=ctx.organization_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before=before.model_dump(mode="json"),
        after=body.model_dump(mode="json"),
        request=request,
    )
    await session.commit()
    return body


@router.get("/link", response_model=BookingLinkOut)
async def get_link(
    ctx: Viewer, session: SessionDep, settings: SettingsDep, request: Request
) -> BookingLinkOut:
    link = await booking_page.link_of(session, ctx.organization_id)
    if link is None:
        return BookingLinkOut(enabled=False, url=None)
    base = public_base(settings, request)
    return BookingLinkOut(enabled=link.enabled, url=f"{base}/book/{link.key}")


@router.put("/link", response_model=BookingLinkOut)
async def put_link(
    body: BookingLinkIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> BookingLinkOut:
    link = await booking_page.set_link(
        session, ctx.organization_id, enabled=body.enabled, new_address=body.new_address
    )
    record(
        session,
        action=actions.BOOKING_LINK_UPDATED,
        entity_type="organization",
        entity_id=ctx.organization_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after=body.model_dump(),
        request=request,
    )
    url = f"{public_base(settings, request)}/book/{link.key}"
    await session.commit()
    return BookingLinkOut(enabled=body.enabled, url=url)
