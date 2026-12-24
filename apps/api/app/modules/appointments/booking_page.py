# ruff: noqa: E501  (HTML and CSS templates read better unwrapped)
"""The booking link: a public page where a customer picks a free time and books it.

- GET  /book/{key}                 days and free times; `?day=&time=` opens the form
- POST /book/{key}                 books it
- GET  /book/cancel/{token}        asks "cancel this booking?" (nothing happens yet)
- POST /book/cancel/{token}        cancels it

No login: the key finds the organization through `booking_links`, then everything runs in that
organization's RLS context. The page shows free times only, never who booked the others. It uses
the same opening hours, locks and checks as the voice agent, so nothing is booked twice. Like the
lead pages it has no script and a strict Content-Security-Policy.
"""

from __future__ import annotations

import datetime as dt
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from app.api.deps import EmailDep, RedisDep, SessionDep, SettingsDep
from app.common import rate_limit
from app.common.phones import InvalidPhone, normalize_in
from app.common.rate_limit import Limit
from app.core.errors import AppError
from app.core.security import decode_token, encode_token
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.appointments import service
from app.modules.appointments.emails import booking_emails, send_all
from app.modules.appointments.models import Appointment, BookingLink
from app.modules.appointments.service import CalendarSettings, DaySlots
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.instant.page import ACCENTS, CSP, _doc, _e, render_message
from app.modules.organizations.models import Organization

public = APIRouter(tags=["booking-public"], include_in_schema=False)

SOURCE = "booking_page"
MAX_BODY = 8_192
MAX_UPCOMING = 3  # per phone number, so one person can't fill the calendar
ACCENT = ACCENTS["violet"]
CSS = """<style>
.bk{max-width:640px;margin:0 auto;padding:28px 18px 60px}.bk h1{font-size:28px;margin:18px 0 6px}.bk .sub{color:var(--muted);margin:0 0 22px}
.bk h2{font-size:17px;margin:26px 0 10px}.chips{display:flex;flex-wrap:wrap;gap:8px;list-style:none;padding:0;margin:0}
.chips a{display:block;min-height:44px;padding:10px 16px;border:1.5px solid var(--line);border-radius:12px;background:var(--card);text-decoration:none;font-weight:600;font-size:15px}
.chips a:hover,.chips a:focus-visible{border-color:var(--a);outline:none}.chips a[aria-current]{background:var(--a);border-color:var(--a);color:#fff}
.bk .foot{color:var(--muted);font-size:13px;margin-top:24px}.bk form{padding:24px 22px;margin-top:8px}.msg form.ask{padding:0;margin:24px 0 0;border:0;background:none;box-shadow:none}.msg p.keep{font-size:15px;margin-top:16px}.back{display:inline-block;margin:4px 0 12px;color:var(--a);font-weight:600}
</style>"""


# ---------- the link (used by the calendar API) ----------


async def link_of(session: AsyncSession, org_id: uuid.UUID) -> BookingLink | None:
    found: BookingLink | None = await session.scalar(
        select(BookingLink).where(BookingLink.organization_id == org_id)
    )
    return found


async def set_link(
    session: AsyncSession, org_id: uuid.UUID, *, enabled: bool, new_address: bool
) -> BookingLink:
    """Switch the page on or off. A new address makes the old one stop working at once."""
    await service.lock(session, org_id)
    link = await link_of(session, org_id)
    if link is None:
        link = BookingLink(key=secrets.token_urlsafe(9), organization_id=org_id, enabled=enabled)
        session.add(link)
    else:
        link.enabled = enabled
        if new_address:
            link.key = secrets.token_urlsafe(9)
    await session.flush()
    return link


async def _resolve(session: AsyncSession, key: str) -> Organization | None:
    if "\x00" in key:
        return None
    link = await session.get(BookingLink, key[:48])
    if link is None or not link.enabled:
        return None
    await set_tenant(session, org_id=link.organization_id)
    return await session.get(Organization, link.organization_id)


# ---------- the customer's own link to cancel ----------

CANCELLED_NOTE = "Cancelled by the customer on the booking page."
JUST_NOW = timedelta(minutes=10)


def cancel_url(settings: ApiSettings, a: Appointment) -> str:
    """Signed, for this one booking, and dead when the booking starts. It holds the organization:
    it must work also when the booking link was switched off or replaced."""
    left = a.starts_at - datetime.now(UTC)
    token = encode_token(settings, "cancel_booking", a.id, left, {"org": str(a.organization_id)})
    return f"/book/cancel/{token}"


async def _own_booking(
    session: AsyncSession, settings: ApiSettings, token: str
) -> tuple[Organization, uuid.UUID] | None:
    try:
        claims = decode_token(settings, "cancel_booking", token)
        org_id = uuid.UUID(str(claims.raw.get("org")))
    except (AppError, ValueError):
        return None
    await set_tenant(session, org_id=org_id)
    org = await session.get(Organization, org_id)
    return (org, claims.user_id) if org else None


def _is_open(a: Appointment | None, org: Organization) -> bool:
    return (
        a is not None
        and a.organization_id == org.id
        and a.source == SOURCE
        and a.starts_at > datetime.now(UTC)
    )


def _no_cancel() -> HTMLResponse:
    text = "This link doesn't work any more. To change a booking, please contact the business."
    return _html(render_message("Nothing to cancel here", text), 404)


async def _again_link(session: AsyncSession, org: Organization) -> str:
    link = await link_of(session, org.id)
    if link is None or not link.enabled:
        return ""
    return f'<p><a class="back" href="/book/{_e(link.key)}">Book another time</a></p>'


def _cancelled(org: Organization, when: str, again: str) -> HTMLResponse:
    text = f"Your booking on {when} with {org.name} is cancelled. They can see it."
    return _html(_message("Booking cancelled", text, again))


def _message(title: str, text: str, more: str) -> str:
    """Like `render_message`, with a button or a link below (`more` is our own HTML)."""
    body = f'{CSS}<div class="wrap"><div class="msg"><h1>{_e(title)}</h1><p>{_e(text)}</p>{more}</div></div>'
    return _doc(title, ACCENT, body)


@public.get("/book/cancel/{token}")
async def ask_cancel(token: str, session: SessionDep, settings: SettingsDep) -> HTMLResponse:
    """Only asks: mail and chat apps open links by themselves."""
    if (own := await _own_booking(session, settings, token)) is None:
        return _no_cancel()
    org, booking_id = own
    a = await session.get(Appointment, booking_id)
    if a is None or not _is_open(a, org):
        return _no_cancel()
    when = service.spoken(a.starts_at.astimezone(ZoneInfo(org.timezone)))
    if a.status == "cancelled":
        return _cancelled(org, when, await _again_link(session, org))
    if a.status != "booked":
        return _no_cancel()
    text = f"{when}, with {org.name}. To change the time, cancel this booking and book again."
    button = (
        f'<form class="ask" method="post" action="/book/cancel/{_e(token)}">'
        '<button type="submit">Yes, cancel it</button></form>'
        '<p class="keep">Want to keep it? Just close this page.</p>'
    )
    return _html(_message("Cancel this booking?", text, button))


@public.post("/book/cancel/{token}")
async def cancel(  # noqa: PLR0917  (one per dependency)
    token: str,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    sender: EmailDep,
    request: Request,
) -> HTMLResponse:
    if (own := await _own_booking(session, settings, token)) is None:
        return _no_cancel()
    org, booking_id = own
    ip = request.client.host if request.client else "unknown"
    try:
        await _count_visit(redis, settings, ip, org.id)
    except AppError as e:
        return _html(render_message("Please wait", e.message), 429)
    await service.lock(session, org.id)
    a = await session.get(Appointment, booking_id, with_for_update=True, populate_existing=True)
    if a is None or not _is_open(a, org) or a.status not in ("booked", "cancelled"):
        return _no_cancel()
    when = service.spoken(a.starts_at.astimezone(ZoneInfo(org.timezone)))
    mails = []
    if a.status == "booked":  # a second tap changes nothing and tells nobody
        a.status = "cancelled"
        a.notes = f"{CANCELLED_NOTE}\n{a.notes}".strip()
        a.updated_at = datetime.now(UTC)
        await service.announce(session, a)
        record(
            session,
            action=actions.APPOINTMENT_UPDATED,
            entity_type="appointment",
            entity_id=a.id,
            organization_id=org.id,
            before={"status": "booked"},
            after={"status": "cancelled", "by": "customer"},
            request=request,
        )
        mails = await booking_emails(
            session, settings, redis, org, when=when, name=a.name, cancelled=True
        )
    again = await _again_link(session, org)
    await session.commit()
    page = _cancelled(org, when, again)
    page.background = BackgroundTask(send_all, sender, mails)
    return page


async def _count_visit(redis: Redis, settings: ApiSettings, ip: str, org_id: uuid.UUID) -> None:
    await rate_limit.hit(redis, Limit.parse("booking_ip", settings.rate_booking_ip), ip)
    await rate_limit.hit(redis, Limit.parse("booking_org", settings.rate_booking_org), str(org_id))


# ---------- the page ----------


def _clock(hhmm: str) -> str:
    return f"{dt.time.fromisoformat(hhmm):%I:%M %p}".lstrip("0")


def _html(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        body,
        status_code=status,
        headers={
            "Content-Security-Policy": CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )


def _not_found() -> HTMLResponse:
    text = "This booking link doesn't work any more. Please ask the business for a new one."
    return _html(render_message("Page not found", text), 404)


def _contact(cfg: CalendarSettings) -> str:
    """The phone and address the business chose to show, if any."""
    parts = []
    if cfg.public_phone:
        tel = "".join(c for c in cfg.public_phone if c.isdigit() or c == "+")
        parts.append(f'Phone: <a href="tel:{_e(tel)}">{_e(cfg.public_phone)}</a>')
    if cfg.public_address:
        parts.append(f"Address: {_e(cfg.public_address)}")
    return f'<p class="foot">{"<br>".join(parts)}</p>' if parts else ""


def _form(key: str, day: DaySlots, time: str, error: str, values: dict[str, str]) -> str:
    err = f'<p class="err" role="alert">{_e(error)}</p>' if error else ""
    return (
        f'<a class="back" href="/book/{_e(key)}?day={day.date}">← Choose another time</a>'
        f'<form id="form" method="post" action="/book/{_e(key)}#form">'
        f"<h2>{_e(day.label)}, {_e(_clock(time))}</h2>{err}"
        f'<input type="hidden" name="day" value="{day.date}"><input type="hidden" name="time" value="{_e(time)}">'
        '<label for="n">Your name</label>'
        f'<input type="text" id="n" name="name" maxlength="120" autocomplete="name" required value="{_e(values.get("name"))}">'
        '<label for="p">Mobile number</label>'
        f'<input type="tel" id="p" name="phone" maxlength="20" autocomplete="tel" inputmode="tel" placeholder="98765 43210" required value="{_e(values.get("phone"))}">'
        '<label for="d">What is it for? (optional)</label>'
        f'<textarea id="d" name="details" maxlength="500">{_e(values.get("details"))}</textarea>'
        '<input type="text" name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true">'
        f'<button type="submit">Book this time</button></form>'
    )


async def _page(
    session: AsyncSession,
    org: Organization,
    key: str,
    *,
    day: str = "",
    time: str = "",
    error: str = "",
    values: dict[str, str] | None = None,
) -> str:
    cfg = service.settings_of(org)
    today = datetime.now(ZoneInfo(org.timezone)).date()
    found = await service.free_slots(
        session, org, today, today + timedelta(days=cfg.max_days_ahead)
    )
    days = [d for d in found if d.times]
    chosen = next((d for d in days if d.date.isoformat() == day), None)
    if chosen and time in chosen.times:
        main = _form(key, chosen, time, error, values or {})
    elif not days:
        main = '<p class="sub">There are no free times right now. Please check again later.</p>'
    else:
        if (day or time) and not error and (chosen is None or time):
            error = "That time is not free any more. Please pick another one."
        shown = chosen or days[0]
        base = f"/book/{_e(key)}?day="
        day_links = "".join(
            f'<li><a href="{base}{d.date}"{" aria-current=true" if d is shown else ""}>{d.date:%a} {d.date.day} {d.date:%b}</a></li>'
            for d in days
        )
        time_links = "".join(
            f'<li><a href="{base}{shown.date}&amp;time={t}">{_clock(t)}</a></li>'
            for t in shown.times
        )
        err = f'<p class="err" role="alert">{_e(error)}</p>' if error else ""
        main = (
            f'{err}<h2>1. Pick a day</h2><ul class="chips">{day_links}</ul>'
            f'<h2>2. Pick a time on {_e(shown.label)}</h2><ul class="chips">{time_links}</ul>'
        )
    body = (
        f'{CSS}<header class="top"><div class="wrap"><div class="mark" aria-hidden="true">{_e(org.name[:1].upper())}</div>'
        f'<div class="brand name">{_e(org.name)}</div></div></header>'
        f'<main class="bk"><h1>Book a time</h1><p class="sub">Each booking is {cfg.slot_minutes} minutes.</p>{main}{_contact(cfg)}'
        f'<p class="foot">Times are in {_e(org.timezone)}. Your details go to {_e(org.name)} for this booking.</p></main>'
    )
    return _doc(f"Book a time with {org.name}", ACCENT, body)


@public.get("/book/{key}")
async def show(key: str, session: SessionDep, day: str = "", time: str = "") -> HTMLResponse:
    org = await _resolve(session, key)
    if org is None:
        return _not_found()
    return _html(await _page(session, org, key, day=day, time=time))


async def _read_form(request: Request) -> dict[str, str]:
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            raise AppError("payload_too_large", "The form is too large.", 413)
    pairs = parse_qsl(raw.decode("utf-8", "replace"), keep_blank_values=True)
    return {k: v.replace("\x00", "").strip() for k, v in pairs[:20]}


async def _book(
    session: AsyncSession, org: Organization, form: dict[str, str], phone: str, request: Request
) -> tuple[Appointment | None, str, bool]:
    """(the booking, the time in words or what went wrong, booked just now). `day` and `time` come from the visitor."""
    try:
        day, hhmm = dt.date.fromisoformat(form.get("day", "")), form.get("time", "")
        start = service.local(org, day, hhmm)
    except (ValueError, OverflowError):
        return None, "Please pick a time.", False
    now = datetime.now(UTC)
    await service.lock(session, org.id)
    theirs = (
        Appointment.organization_id == org.id,
        Appointment.phone_e164 == phone,
        Appointment.source == SOURCE,
        Appointment.status == "booked",
        Appointment.starts_at > now,
    )
    twice = await session.scalar(select(Appointment).where(*theirs, Appointment.starts_at == start))
    if twice is not None:  # sent twice (refresh, double tap): booked once
        return twice, service.spoken(start), False
    if (await session.scalar(select(func.count()).where(*theirs)) or 0) >= MAX_UPCOMING:
        return (
            None,
            "This number already has several bookings. Please contact the business.",
            False,
        )
    cfg = service.settings_of(org)
    today = now.astimezone(ZoneInfo(org.timezone)).date()
    if not today <= day <= today + timedelta(days=cfg.max_days_ahead):
        return None, "Please pick a time.", False
    if hhmm not in (await service.free_slots(session, org, day, day))[0].times:
        return (
            None,
            "That time is not free. Please pick another one.",
            False,
        )  # taken, closed, past
    a = Appointment(
        id=uuid.uuid4(),
        organization_id=org.id,
        kind="appointment",
        status="booked",
        source=SOURCE,
        starts_at=start,
        ends_at=start + timedelta(minutes=cfg.slot_minutes),
        name=form["name"][:120],
        phone_e164=phone,
        details=form.get("details", "")[:500],
        notes="",
        contact_id=await service.contact_for_phone(session, org.id, phone),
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
        after={"kind": a.kind, "source": SOURCE, "starts_at": start.isoformat()},
        request=request,
    )
    return a, service.spoken(start), True


@public.post("/book/{key}")
async def book(  # noqa: PLR0917  (one per dependency)
    key: str,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    sender: EmailDep,
    request: Request,
) -> HTMLResponse:
    org = await _resolve(session, key)
    if org is None:
        return _not_found()
    form = await _read_form(request)
    if form.get("website"):  # the hidden bot trap was filled in
        return _html(render_message("Thank you", "Your request was received."))
    day, time = form.get("day", ""), form.get("time", "")

    async def again(error: str, status: int) -> HTMLResponse:
        page = await _page(session, org, key, day=day, time=time, error=error, values=form)
        await session.rollback()  # let go of the calendar lock
        return _html(page, status)

    ip = request.client.host if request.client else "unknown"
    try:
        await _count_visit(redis, settings, ip, org.id)
    except AppError as e:
        return await again(e.message, 429)
    phone, wrong = "", "Please enter your name and a valid Indian mobile number."
    try:
        phone = normalize_in(form.get("phone", ""))
    except InvalidPhone as e:
        if form.get("phone") and form.get("name"):
            wrong = str(e)
    if not (phone and form.get("name")):
        return await again(wrong, 422)
    business, cfg = org.name, service.settings_of(org)
    booked, text, new = await _book(session, org, form, phone, request)
    if booked is None:
        return await again(text, 409)
    mails = (
        await booking_emails(session, settings, redis, org, when=text, name=form["name"][:120])
        if new
        else []
    )
    # The private link only for whoever booked a moment ago: somebody who knows a customer's number
    # and time could send the form again.
    own = new or (
        booked.name == form["name"][:120] and booked.created_at > datetime.now(UTC) - JUST_NOW
    )
    link = cancel_url(settings, booked) if own else ""
    await session.commit()
    # The phone and address only when the business entered them (booking settings).
    where = f" Address: {cfg.public_address.rstrip('.')}." if cfg.public_address else ""
    ask = f"call {business} on {cfg.public_phone}" if cfg.public_phone else f"contact {business}"
    done = f"{text}, with {business}.{where} Please note this time. For questions, {ask}."
    more = (
        (
            f'<p><a class="back" href="{_e(link)}">Cancel this booking</a></p><p class="foot">This link is private: '
            "keep it (copy it, or keep this page open). It works until the booking starts. To change "
            "the time, cancel and book again.</p>"
        )
        if link
        else ""
    )
    page = _html(_message("Thank you, you're booked", done, more))
    page.background = BackgroundTask(send_all, sender, mails)
    return page
