"""Instant leads: a lead leaves their number (our web page, the owner's site, or a test) and the
agent calls them a few minutes later.

How a lead becomes a call (all in one transaction):
1. The contact is found or made (by phone), and the consent they just gave is stored as a
   consent record (purpose = the setup's call category, source web_form, the exact text).
2. The call time is "now + delay". If that is outside the calling window or days, then, per
   the owner's choice: call later (when the window next opens, + delay), hold the lead for a
   person, or don't call.
3. The contact joins the agent's always-on instant campaign (kind = instant) as a queued job
   with a queued call due at that time. The normal dispatcher picks it up, and the compliance
   gate checks it again when it dials (consent, DND, suppression, KYC, window).

Nothing here dials: no call can skip the gate.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import secrets
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrgContext
from app.common.phones import InvalidPhone, normalize_in
from app.common.storage import ObjectStorage
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.agent_builder.llm import BuilderModel
from app.modules.agents.config import AgentConfig
from app.modules.agents.models import Agent
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import service as billing
from app.modules.calls.explain import why_not_called
from app.modules.calls.models import Call
from app.modules.calls.service import (
    MAX_LEAD_CALLS_PER_DAY,
    cancel_queued,
    lead_calls_today,
)
from app.modules.campaigns import checks
from app.modules.campaigns.models import Campaign, CampaignContact, DispatchRegistry
from app.modules.compliance import gate
from app.modules.compliance.gate import MESSAGES
from app.modules.compliance.models import PhoneNumber
from app.modules.contacts.models import ConsentRecord, Contact
from app.modules.contacts.service import consent_expiry, existing_by_phone, suppressed_phones
from app.modules.instant import media
from app.modules.instant import page as pages
from app.modules.instant.models import InstantLead, InstantRoute, InstantSetup
from app.modules.instant.schemas import LeadOut, MediaOut, Reason, SetupOut, SetupUpdate
from app.modules.organizations.models import Organization

log = logging.getLogger(__name__)

DEFAULT_CONSENT = (
    "I agree that {business} may call me on this number about my enquiry. The call may be "
    "made by an AI voice assistant and may be recorded."
)
OPEN_JOB = ("queued", "active")
NOT_TO_BE_CALLED = "This number asked not to be called."
MAX_FIELDS = 20
PHONE_KEYS = ("phone", "mobile", "phone_number", "number", "contact", "whatsapp")
NAME_KEYS = ("name", "full_name", "fullname", "first_name")
TRUE = {"1", "true", "yes", "on", "y", "agree", "agreed"}
SKIP_KEYS = {"consent", "consent_text", "website"}  # website = the form's bot trap

log = logging.getLogger(__name__)


# ---------- set-up ----------


def _slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "page"
    return f"{base}-{secrets.token_hex(3)}"


def public_base(settings: ApiSettings, request: Request | None) -> str:
    if settings.public_api_url:
        return settings.public_api_url.rstrip("/")
    return str(request.base_url).rstrip("/") if request else ""


async def find_setup(
    session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID
) -> InstantSetup | None:
    return (
        await session.execute(
            select(InstantSetup).where(
                InstantSetup.organization_id == org_id, InstantSetup.agent_id == agent_id
            )
        )
    ).scalar_one_or_none()


async def get_or_create(session: AsyncSession, ctx: OrgContext, agent: Agent) -> InstantSetup:
    setup = await find_setup(session, ctx.organization_id, agent.id)
    if setup is not None:
        return setup
    org = await session.get(Organization, ctx.organization_id)
    business = (org.name if org else agent.name)[:80]
    setup = InstantSetup(
        organization_id=ctx.organization_id,
        agent_id=agent.id,
        slug=_slug(business),
        intake_key=secrets.token_urlsafe(24),
        business_name=business,
        consent_text=DEFAULT_CONSENT.format(business=business)[:400],
    )
    session.add(setup)
    await session.flush()
    await session.execute(
        insert(InstantRoute).values(
            [
                {
                    "key": setup.slug,
                    "kind": "page",
                    "organization_id": ctx.organization_id,
                    "setup_id": setup.id,
                },
                {
                    "key": setup.intake_key,
                    "kind": "intake",
                    "organization_id": ctx.organization_id,
                    "setup_id": setup.id,
                },
            ]
        )
    )
    return setup


def _sync_campaign(c: Campaign, setup: InstantSetup, agent: Agent) -> None:
    c.call_category = setup.call_category
    c.window_start, c.window_end, c.weekdays = (
        setup.window_start,
        setup.window_end,
        list(setup.weekdays),
    )
    c.max_attempts, c.retry_interval_min = setup.max_attempts, setup.retry_interval_min
    c.phone_number_id = setup.phone_number_id
    if agent.current_version_id:
        c.agent_version_id = agent.current_version_id
    c.name = f"Instant leads: {agent.name}"[:120]


def _draft_campaign(setup: InstantSetup, agent: Agent) -> Campaign:
    """An unsaved campaign with the setup's rules, for the gate's set-up checks."""
    c = Campaign(
        organization_id=setup.organization_id,
        agent_id=agent.id,
        kind="instant",
        audience={"all": False, "tags": []},
        timezone="Asia/Kolkata",
        content_category=None,
    )
    _sync_campaign(c, setup, agent)
    return c


TIME_CODES = {r.value for r in checks.TIME_REASONS}


async def blockers(
    session: AsyncSession, setup: InstantSetup, agent: Agent, settings: ApiSettings
) -> list[Reason]:
    out: list[Reason] = []
    if agent.current_version_id is None:
        out.append(Reason(code="agent_not_published", message="Publish the agent first."))
    if setup.source_mode == "undecided":
        out.append(Reason(code="source_missing", message="Choose where your leads come from."))
    if setup.phone_number_id is None:
        out.append(Reason(code="number_missing", message="Choose the number calls go out from."))
        return out
    inputs = await checks.load_inputs(session, _draft_campaign(setup, agent), settings)
    for r in inputs.campaign_reasons(datetime.now(UTC)):
        if r.value not in TIME_CODES:
            out.append(Reason(code=r.value, message=MESSAGES[r]))
    return out


async def setup_out(
    session: AsyncSession,
    setup: InstantSetup,
    agent: Agent,
    settings: ApiSettings,
    request: Request | None,
) -> SetupOut:
    base = public_base(settings, request)
    return SetupOut(
        agent_id=agent.id,
        live=setup.live,
        source_mode=setup.source_mode,  # type: ignore[arg-type]
        call_category=setup.call_category,  # type: ignore[arg-type]
        delay_s=setup.delay_s,
        after_hours=setup.after_hours,  # type: ignore[arg-type]
        window_start=setup.window_start.isoformat(timespec="minutes"),
        window_end=setup.window_end.isoformat(timespec="minutes"),
        weekdays=list(setup.weekdays),
        max_attempts=setup.max_attempts,
        retry_interval_min=setup.retry_interval_min,
        phone_number_id=setup.phone_number_id,
        campaign_id=setup.campaign_id,
        business_name=setup.business_name,
        consent_text=setup.consent_text,
        page=setup.page,
        page_built_at=setup.page_built_at,
        page_credits=settings.instant_page_credits,
        media=MediaOut(**media.current(setup.media)),
        page_path=f"/p/{setup.slug}",
        page_url=f"{base}/p/{setup.slug}",
        intake_url=f"{base}/api/v1/leads/{setup.intake_key}",
        intake_key=setup.intake_key,
        blockers=await blockers(session, setup, agent, settings),
        agent_published=agent.current_version_id is not None,
    )


async def save_setup(
    session: AsyncSession,
    ctx: OrgContext,
    setup: InstantSetup,
    agent: Agent,
    *,
    body: SetupUpdate,
    request: Request,
) -> None:
    data = body.model_dump(exclude_unset=True)
    if "phone_number_id" in data and data["phone_number_id"] is not None:
        number = await session.get(PhoneNumber, data["phone_number_id"])
        if number is None or number.organization_id != ctx.organization_id:
            raise AppError(
                "phone_number_not_found",
                "Calling number not found",
                404,
                {"field": "phone_number_id"},
            )
    if "page" in data and data["page"] is not None:
        data["page"] = pages.clip_page(data["page"])
    start = data.get("window_start", setup.window_start)
    end = data.get("window_end", setup.window_end)
    if start >= end:
        raise AppError(
            "invalid_window",
            "The calling window must start before it ends.",
            422,
            {"field": "window_end"},
        )
    for k, v in data.items():
        setattr(setup, k, v)
    setup.updated_at = datetime.now(UTC)
    if setup.campaign_id:
        c = await session.get(Campaign, setup.campaign_id)
        if c is not None:
            _sync_campaign(c, setup, agent)
    record(
        session,
        action=actions.INSTANT_UPDATED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={k: str(v) for k, v in data.items() if k != "page"}
        | ({"page": "edited"} if "page" in data else {}),
        request=request,
    )


async def set_live(
    session: AsyncSession,
    ctx: OrgContext,
    setup: InstantSetup,
    agent: Agent,
    *,
    live: bool,
    settings: ApiSettings,
    request: Request,
) -> None:
    now = datetime.now(UTC)
    c = (
        await session.get(Campaign, setup.campaign_id, with_for_update=True)
        if setup.campaign_id
        else None
    )
    if live:
        problems = await blockers(session, setup, agent, settings)
        if problems:
            raise AppError(
                "instant_not_ready",
                "The agent can't take leads yet. Fix these first.",
                422,
                {"reasons": [p.model_dump() for p in problems]},
            )
        if c is None:
            c = _draft_campaign(setup, agent)
            c.created_by = ctx.user.id
            c.description = "Calls new leads a few minutes after they leave their number."
            session.add(c)
            await session.flush()
            setup.campaign_id = c.id
        _sync_campaign(c, setup, agent)
        c.status, c.launched_at, c.start_at, c.updated_at = (
            "running",
            c.launched_at or now,
            c.start_at or now,
            now,
        )
        await session.execute(
            insert(DispatchRegistry)
            .values(campaign_id=c.id, organization_id=c.organization_id)
            .on_conflict_do_nothing()
        )
    elif c is not None and c.status == "running":
        # Switched off: nothing new is queued, and calls still waiting are cancelled so no
        # one is called hours or days late when it is switched on again. Their leads are
        # kept for a person ("Call now").
        c.status, c.updated_at = "paused", now
        await cancel_queued(
            session, ctx.organization_id, campaign_id=c.id, reason="instant leads switched off"
        )
        cancelled = select(Call.id).where(Call.campaign_id == c.id, Call.status == "cancelled")
        await session.execute(
            update(InstantLead)
            .where(InstantLead.call_id.in_(cancelled), InstantLead.status == "scheduled")
            .values(status="held", reason="Taking leads was switched off before the call.")
        )
    setup.live, setup.updated_at = live, now
    record(
        session,
        action=actions.INSTANT_LIVE if live else actions.INSTANT_PAUSED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )


async def agent_deleted(session: AsyncSession, ctx: OrgContext, agent: Agent) -> None:
    """The agent is gone: stop its instant campaign and cancel calls not yet made."""
    setup = await find_setup(session, ctx.organization_id, agent.id)
    if setup is None:
        return
    now = datetime.now(UTC)
    setup.live, setup.updated_at = False, now
    c = (
        await session.get(Campaign, setup.campaign_id, with_for_update=True)
        if setup.campaign_id
        else None
    )
    if c is not None and c.status not in ("stopped", "completed"):
        c.status, c.stopped_at, c.updated_at = "stopped", now, now
        await cancel_queued(session, ctx.organization_id, campaign_id=c.id, reason="agent deleted")


# ---------- the web page ----------


async def build_page(
    session: AsyncSession,
    ctx: OrgContext,
    setup: InstantSetup,
    agent: Agent,
    *,
    llm: BuilderModel,
    settings: ApiSettings,
    notes: str,
    request: Request,
    brief: dict[str, Any] | None = None,
) -> None:
    """Write the page with AI and charge its credits (refused before the model call when too
    few are left; not charged if writing fails, because nothing is committed then)."""
    cost = settings.instant_page_credits
    await billing.require_free_credits(session, ctx.organization_id, cost)
    cfg = AgentConfig.model_validate(agent.draft_config)
    page = await pages.write_page(
        llm,
        agent_name=agent.name,
        description=cfg.description,
        business=f"Business name: {setup.business_name}\n{cfg.business_info}",
        objective=cfg.primary_objective,
        extra=notes,
        brief=pages.PageBrief.model_validate(brief) if brief else None,
    )
    await billing.charge_credits(session, ctx.organization_id, cost, "instant_page")
    now = datetime.now(UTC)
    setup.page, setup.page_built_at, setup.updated_at = page, now, now
    if setup.source_mode == "undecided":
        setup.source_mode = "page"
    if brief and brief.get("business_name"):
        setup.business_name = page["business_name"]
    record(
        session,
        action=actions.INSTANT_PAGE_BUILT,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"credits": cost},
        request=request,
    )


async def edit_page(
    session: AsyncSession,
    ctx: OrgContext,
    setup: InstantSetup,
    agent: Agent,
    *,
    llm: BuilderModel,
    change: str,
    request: Request,
) -> None:
    """Change the built page by a request in plain words. Free (rate limited)."""
    if not setup.page:
        raise AppError("page_missing", "Build the page first.", 409)
    setup.page = await pages.edit_page(llm, setup.page, change)
    setup.updated_at = datetime.now(UTC)
    record(
        session,
        action=actions.INSTANT_PAGE_EDITED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"request": change[:300]},
        request=request,
    )


# ---------- leads ----------


# ---------- logo and photos ----------


async def add_media(
    session: AsyncSession,
    ctx: OrgContext,
    setup: InstantSetup,
    *,
    storage: ObjectStorage,
    data: bytes,
    kind: str,
    request: Request | None,
) -> None:
    """Clean and store one picture. A new logo replaces the old one; up to MAX_PHOTOS photos."""
    await session.refresh(setup, with_for_update=True)  # two uploads at once: one at a time
    m = media.current(setup.media)
    if kind == "photo" and len(m["photos"]) >= media.MAX_PHOTOS:
        raise AppError(
            "too_many_photos",
            f"A page can have up to {media.MAX_PHOTOS} photos. Remove one first.",
            422,
        )
    clean = await asyncio.to_thread(media.process, data, kind)
    image_id = uuid.uuid4().hex
    await asyncio.to_thread(
        storage.put_bytes,
        media.key(setup.organization_id, setup.agent_id, image_id),
        clean,
        "image/webp",
    )
    old = m["logo"] if kind == "logo" else None
    if kind == "logo":
        m["logo"] = image_id
    else:
        m["photos"].append(image_id)
    setup.media, setup.updated_at = m, datetime.now(UTC)
    record(
        session,
        action=actions.INSTANT_MEDIA_ADDED,
        entity_type="instant_setup",
        entity_id=setup.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
        after={"kind": kind, "image_id": image_id, "bytes": len(clean)},
    )
    if old:
        await _drop_file(storage, setup, old)


async def remove_media(
    session: AsyncSession,
    ctx: OrgContext,
    setup: InstantSetup,
    *,
    storage: ObjectStorage,
    image_id: str,
    request: Request | None,
) -> None:
    await session.refresh(setup, with_for_update=True)
    m = media.current(setup.media)
    if image_id not in media.ids(m):
        raise AppError("not_found", "That picture isn't on this page.", 404)
    m["photos"] = [p for p in m["photos"] if p != image_id]
    if m["logo"] == image_id:
        m["logo"] = None
    setup.media, setup.updated_at = m, datetime.now(UTC)
    record(
        session,
        action=actions.INSTANT_MEDIA_REMOVED,
        entity_type="instant_setup",
        entity_id=setup.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
        before={"image_id": image_id},
    )
    await _drop_file(storage, setup, image_id)


async def make_cover(session: AsyncSession, setup: InstantSetup, image_id: str) -> None:
    """The first photo is the big one at the top of the page."""
    await session.refresh(setup, with_for_update=True)
    m = media.current(setup.media)
    if image_id not in m["photos"]:
        raise AppError("not_found", "That photo isn't on this page.", 404)
    m["photos"] = [image_id, *(p for p in m["photos"] if p != image_id)]
    setup.media, setup.updated_at = m, datetime.now(UTC)


async def _drop_file(storage: ObjectStorage, setup: InstantSetup, image_id: str) -> None:
    try:
        await asyncio.to_thread(
            storage.delete, media.key(setup.organization_id, setup.agent_id, image_id)
        )
    except Exception:  # a leftover file is harmless: it is no longer listed, so never served
        log.warning("instant media delete failed", exc_info=True)


async def resolve(session: AsyncSession, key: str, kind: str) -> InstantSetup | None:
    """Public request -> its setup, then everything else runs in that org's tenant context."""
    if "\x00" in key:
        return None
    route = (
        await session.execute(
            select(InstantRoute).where(InstantRoute.key == key, InstantRoute.kind == kind)
        )
    ).scalar_one_or_none()
    if route is None:
        return None
    await set_tenant(session, org_id=route.organization_id)
    setup = await session.get(InstantSetup, route.setup_id)
    if setup is None:
        return None
    agent = await session.get(Agent, setup.agent_id)
    return setup if agent is not None and agent.deleted_at is None else None


def _text(value: Any) -> str:
    """Without what the database can't store (NUL, half characters): a lead must not be lost to
    a broken form tool."""
    return str(value).replace("\x00", "").encode("utf-8", "ignore").decode()


def parse_payload(raw: dict[str, Any]) -> tuple[str, str, bool, str, dict[str, str]]:
    """name, phone, consent, consent text, other fields (strings, clipped)."""
    flat = {_text(k).strip().lower(): _text(v) if isinstance(v, str) else v for k, v in raw.items()}
    phone = next((str(flat[k]) for k in PHONE_KEYS if flat.get(k)), "")
    name = next((str(flat[k]) for k in NAME_KEYS if flat.get(k)), "")
    consent_raw = flat.get("consent")
    consent = consent_raw is True or str(consent_raw or "").strip().lower() in TRUE
    consent_text = str(flat.get("consent_text") or "")[:400]
    fields: dict[str, str] = {}
    for k, v in flat.items():
        if (
            k in SKIP_KEYS
            or k in PHONE_KEYS
            or k in NAME_KEYS
            or v is None
            or isinstance(v, (dict, list))
        ):
            continue
        if len(fields) >= MAX_FIELDS:
            break
        key = re.sub(r"[^a-z0-9_]+", "_", k)[:40].strip("_")
        if key:
            fields[key] = str(v)[:500]
    return " ".join(name.split())[:120], phone, consent, consent_text, fields


def _ideal(setup: InstantSetup, t: datetime) -> gate.Contact:
    return gate.Contact(
        consents=(
            gate.Consent(
                purpose=setup.call_category,
                captured_at=t - timedelta(seconds=1),
                expires_at=t + timedelta(days=9),
                dlt_registered=True,
            ),
        ),
        dnd="clear",
    )


def _in_hours(inputs: checks.Inputs, setup: InstantSetup, t: datetime) -> bool:
    return not (set(inputs.check(_ideal(setup, t), t).reasons) & checks.TIME_REASONS)


Slot = tuple[time, time]


async def page_times(
    session: AsyncSession, settings: ApiSettings, setup: InstantSetup
) -> list[str]:
    """The best times to call this business can keep."""
    agent = await session.get(Agent, setup.agent_id)
    if agent is None:
        return [pages.ASAP]
    inputs = await checks.load_inputs(session, _draft_campaign(setup, agent), settings)
    start, end = inputs.window()
    return pages.best_times((time.fromisoformat(start), time.fromisoformat(end)))


async def promised_at(
    session: AsyncSession,
    settings: ApiSettings,
    setup: InstantSetup,
    lead: InstantLead,
    *,
    slot: Slot | None,
    now: datetime,
) -> datetime | None:
    """The call time to tell the person who sent the form. A number that must not be called gets
    the time everybody else would get, so the answer gives nothing away."""
    if lead.status == "scheduled":
        return lead.call_at
    if lead.status == "duplicate" and lead.contact_id and setup.campaign_id:
        due: datetime | None = await session.scalar(
            select(CampaignContact.next_attempt_at).where(
                CampaignContact.campaign_id == setup.campaign_id,
                CampaignContact.contact_id == lead.contact_id,
            )
        )
        return due or now
    if lead.status == "skipped" and lead.reason == NOT_TO_BE_CALLED:
        return await page_call_at(session, settings, setup, now, slot)
    return None


async def page_call_at(
    session: AsyncSession,
    settings: ApiSettings,
    setup: InstantSetup,
    now: datetime,
    slot: Slot | None = None,
) -> datetime | None:
    """When somebody who leaves their number now would be called; None = no call by itself."""
    agent = await session.get(Agent, setup.agent_id)
    c = await session.get(Campaign, setup.campaign_id) if setup.campaign_id else None
    if c is None or agent is None or not _calls_leads(setup, c, agent):
        return None
    _sync_campaign(c, setup, agent)
    return _call_time(await checks.load_inputs(session, c, settings), setup, now, slot=slot)


def _calls_leads(setup: InstantSetup, c: Campaign | None, agent: Agent | None) -> bool:
    return bool(
        setup.live
        and c is not None
        and agent is not None
        and agent.deleted_at is None
        and agent.current_version_id is not None
        and c.status == "running"
    )


def _call_time(
    inputs: checks.Inputs,
    setup: InstantSetup,
    at: datetime,
    *,
    manual: bool = False,
    slot: Slot | None = None,
) -> datetime | None:
    """After the wait, or when calling hours open next (None: they never do, or the owner
    chose not to call a lead that comes outside them). `slot`: only in this part of the day,
    today if it is still possible, else on the next calling day."""
    wait = timedelta(seconds=0 if manual else setup.delay_s)
    call_at = at + wait
    open_now = _in_hours(inputs, setup, call_at)
    if not open_now and not manual and setup.after_hours in ("skip", "hold"):
        return None
    if slot is not None:
        t, end = call_at, call_at + checks.HORIZON
        while t <= end:
            if slot[0] <= t.astimezone(pages.IST).time() < slot[1] and _in_hours(inputs, setup, t):
                return t
            t = t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0) + checks.STEP
        # Nothing fits (the calling hours changed since the page was opened): as soon as possible.
    if open_now:
        return call_at
    opens = checks.next_allowed_at(inputs, _ideal(setup, call_at), call_at)
    return opens + wait if opens else None


async def intake(
    session: AsyncSession,
    settings: ApiSettings,
    setup: InstantSetup,
    *,
    source: str,
    name: str,
    phone: str,
    consent: bool,
    consent_text: str,
    fields: dict[str, str],
    ip: str = "",
    now: datetime | None = None,
) -> InstantLead:
    """Store the lead and, when the agent is live, queue its call. Raises AppError for a bad
    phone number or a missing consent (the lead is not stored then)."""
    at = now or datetime.now(UTC)
    if not consent:
        raise AppError(
            "consent_missing",
            "The person must agree to be called before we can call them.",
            422,
            {"field": "consent"},
        )
    try:
        e164 = normalize_in(phone)
    except InvalidPhone as e:
        raise AppError("invalid_phone", str(e), 422, {"field": "phone"}) from e
    # One lead at a time per agent: two forms sent at once by the same person must not both
    # create the contact or the job (unique rows), nor both queue a call.
    await session.refresh(setup, with_for_update=True)
    org_id = setup.organization_id
    text = (consent_text or setup.consent_text)[:400]
    lead = InstantLead(
        id=uuid.uuid4(),
        organization_id=org_id,
        agent_id=setup.agent_id,
        source=source,
        name=name,
        phone_e164=e164,
        fields=fields,
        consent_text=text,
        status="waiting",
        ip_hash=hashlib.sha256(f"{org_id}:{ip}".encode()).hexdigest()[:32] if ip else "",
        created_at=at,
    )
    session.add(lead)

    contact = await existing_by_phone(session, org_id, e164)
    if contact is None:
        contact = Contact(organization_id=org_id, phone_e164=e164, name=name, source="instant")
        session.add(contact)
        await session.flush()
    elif name and not contact.name:
        contact.name = name
    lead.contact_id = contact.id
    session.add(
        ConsentRecord(
            organization_id=org_id,
            contact_id=contact.id,
            purpose=setup.call_category,
            source="web_form",
            captured_at=at,
            expires_at=consent_expiry(settings, setup.call_category, at),
            evidence_ref=f"instant-lead:{lead.id} {text}"[:500],
        )
    )
    if (
        source != "test"
        and await lead_calls_today(session, org_id, e164, at) >= MAX_LEAD_CALLS_PER_DAY
    ):
        lead.status = "held"
        lead.reason = "This number was already sent several times today; waiting for you."
        await session.flush()
        return lead
    slot = pages.chosen_slot(_best_time(fields))
    await _schedule(session, settings, setup, lead, contact, at, manual=False, slot=slot)
    return lead


def _best_time(fields: dict[str, str]) -> str:
    """Our page saves it under its readable name, a website or API sends `best_time`."""
    return fields.get("best_time") or fields.get(pages.FORM_FIELDS["best_time"]) or ""


async def _schedule(  # noqa: PLR0917
    session: AsyncSession,
    settings: ApiSettings,
    setup: InstantSetup,
    lead: InstantLead,
    contact: Contact,
    at: datetime,
    *,
    manual: bool,
    slot: Slot | None = None,
) -> None:
    """Queue the lead's call, or record why not. `manual` = a person pressed "Call now":
    no wait, and outside calling hours it is called when they open (never held/skipped)."""
    org_id = setup.organization_id
    agent = await session.get(Agent, setup.agent_id)
    c = (
        await session.get(Campaign, setup.campaign_id, with_for_update=True)
        if setup.campaign_id
        else None
    )
    if c is None or agent is None or not _calls_leads(setup, c, agent):
        lead.status = "waiting"
        lead.reason = (
            "Take leads is switched off, so this lead was saved without a call. Choose a calling "
            "number, switch on Take leads, then press Call now."
        )
        await session.flush()
        return
    if (
        contact.status != "active"
        or contact.phone_e164 is None
        or (contact.phone_e164 in await suppressed_phones(session, org_id, [contact.phone_e164]))
    ):
        lead.status, lead.reason = "skipped", NOT_TO_BE_CALLED
        await session.flush()
        return

    _sync_campaign(c, setup, agent)
    inputs = await checks.load_inputs(session, c, settings)
    call_at = _call_time(inputs, setup, at, manual=manual, slot=slot)
    if call_at is None:
        lead.status, lead.reason = (
            ("skipped", "Arrived outside calling hours; set not to call.")
            if not manual and setup.after_hours == "skip"
            else ("held", "Arrived outside calling hours; waiting for you.")
            if not manual and setup.after_hours == "hold"
            else ("held", "The calling hours never open; check the calling days.")
        )
        await session.flush()
        return

    job = (
        await session.execute(
            select(CampaignContact)
            .where(CampaignContact.campaign_id == c.id, CampaignContact.contact_id == contact.id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if job is not None and job.status in OPEN_JOB:
        lead.status, lead.reason = "duplicate", "A call to this number is already planned."
        await session.flush()
        return
    if job is None:
        job = CampaignContact(organization_id=org_id, campaign_id=c.id, contact_id=contact.id)
        session.add(job)
    job.status, job.attempts, job.next_attempt_at, job.last_outcome, job.blocked_reasons = (
        "queued",
        0,
        call_at,
        None,
        [],
    )
    await session.flush()
    number = await session.get(PhoneNumber, c.phone_number_id) if c.phone_number_id else None
    call = Call(
        organization_id=org_id,
        campaign_id=c.id,
        campaign_contact_id=job.id,
        contact_id=contact.id,
        agent_version_id=agent.current_version_id,
        phone_number_id=c.phone_number_id,
        attempt_no=1,
        direction="outbound",
        provider=number.provider if number else settings.telephony_provider,
        from_e164=number.e164 if number else None,
        to_e164=contact.phone_e164,
        status="queued",
        # One round per lead; retries add "#<attempt>" (campaigns/dispatcher.py _retry_key).
        idempotency_key=f"lead:{lead.id}"
        if not manual
        else f"lead:{lead.id}:{uuid.uuid4().hex[:8]}",
        queued_at=at,
    )
    session.add(call)
    await session.flush()
    lead.call_id, lead.call_at, lead.status, lead.reason = call.id, call_at, "scheduled", ""
    await session.execute(
        insert(DispatchRegistry)
        .values(campaign_id=c.id, organization_id=org_id)
        .on_conflict_do_nothing()
    )


CALLABLE_LATER = ("held", "waiting", "skipped")


async def call_now(
    session: AsyncSession,
    ctx: OrgContext,
    setup: InstantSetup,
    lead_id: uuid.UUID,
    *,
    settings: ApiSettings,
    request: Request | None,
) -> InstantLead:
    """A person decides to call a lead that was held, saved while not live, or skipped
    after hours. The consent the lead gave is still checked by the gate when it dials."""
    await session.refresh(setup, with_for_update=True)
    lead = (
        await session.execute(
            select(InstantLead)
            .where(
                InstantLead.id == lead_id,
                InstantLead.organization_id == ctx.organization_id,
                InstantLead.agent_id == setup.agent_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if lead is None:
        raise AppError("lead_not_found", "Lead not found", 404)
    if lead.status not in CALLABLE_LATER:
        raise AppError("lead_not_callable", "This lead already has a call.", 409)
    if not setup.live:
        raise AppError(
            "instant_not_live",
            "Switch on Take leads at the top of the Instant leads tab first (choose a calling "
            "number in Calling rules). Then press Call now.",
            409,
        )
    contact = await session.get(Contact, lead.contact_id) if lead.contact_id else None
    if contact is None or contact.deleted_at is not None:
        raise AppError("lead_not_callable", "This person's details were removed.", 409)
    await _schedule(session, settings, setup, lead, contact, datetime.now(UTC), manual=True)
    if lead.status != "scheduled":
        raise AppError("lead_not_callable", lead.reason, 409)
    record(
        session,
        action=actions.INSTANT_LEAD_CALLED,
        entity_type="instant_lead",
        entity_id=lead.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )
    return lead


async def list_leads(
    session: AsyncSession,
    org_id: uuid.UUID,
    agent_id: uuid.UUID | None,
    limit: int = 100,
    *,
    lead_id: uuid.UUID | None = None,
) -> list[LeadOut]:
    stmt = (
        select(InstantLead, Call)
        .outerjoin(Call, Call.id == InstantLead.call_id)
        .where(InstantLead.organization_id == org_id)
        .order_by(InstantLead.created_at.desc())
        .limit(limit)
    )
    if agent_id:
        stmt = stmt.where(InstantLead.agent_id == agent_id)
    if lead_id:
        stmt = stmt.where(InstantLead.id == lead_id)
    rows = (await session.execute(stmt)).all()
    return [
        LeadOut(
            id=lead.id,
            source=lead.source,
            name=lead.name,
            phone_e164=lead.phone_e164,
            fields=lead.fields,
            status=lead.status,  # type: ignore[arg-type]
            reason=lead.reason or why_not_called(call),
            call_at=lead.call_at,
            call_id=lead.call_id,
            call_status=call.status if call else None,
            contact_id=lead.contact_id,
            created_at=lead.created_at,
        )
        for lead, call in rows
    ]


async def rotate_key(session: AsyncSession, setup: InstantSetup) -> None:
    """A new intake key; the old one stops working at once."""
    await session.execute(delete(InstantRoute).where(InstantRoute.key == setup.intake_key))
    setup.intake_key = secrets.token_urlsafe(24)
    session.add(
        InstantRoute(
            key=setup.intake_key,
            kind="intake",
            organization_id=setup.organization_id,
            setup_id=setup.id,
        )
    )
