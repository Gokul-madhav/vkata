"""Instant leads routes.

- `/api/v1/agents/{agent_id}/instant...` (managers): set-up, go live, build/edit the page,
  test lead, lead list, new intake key.
- `/api/v1/leads/{intake_key}` (public, POST): the owner's own site or form posts leads here.
- `/p/{slug}` (public, GET/POST): the hosted page and its form.

Public routes find the organization through `instant_routes` and then run under that
organization's RLS context. They are rate limited per IP and per agent.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    Manager,
    OrgContext,
    RedisDep,
    SessionDep,
    SettingsDep,
    StorageDep,
    Viewer,
)
from app.common import rate_limit
from app.common.rate_limit import Limit
from app.common.storage import StorageError
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.agent_builder.llm import BuilderModel
from app.modules.agents.models import Agent
from app.modules.agents.service import get_agent
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.instant import media, service
from app.modules.instant import page as pages
from app.modules.instant.models import InstantSetup
from app.modules.instant.schemas import (
    BuildPageIn,
    EditPageIn,
    LeadAccepted,
    LeadOut,
    LiveIn,
    SetupOut,
    SetupUpdate,
    TestLeadIn,
)

router = APIRouter(tags=["instant"])
public = APIRouter(tags=["instant-public"], include_in_schema=False)

MAX_BODY = 16_384


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _builder(request: Request) -> BuilderModel:
    llm: BuilderModel = request.app.state.agent_builder
    return llm


async def _load(
    session: AsyncSession, ctx: OrgContext, agent_id: uuid.UUID
) -> tuple[Agent, InstantSetup]:
    agent = await get_agent(session, ctx, agent_id)
    setup = await service.get_or_create(session, ctx, agent)
    return agent, setup


@router.get("/agents/{agent_id}/instant", response_model=SetupOut)
async def get_setup(
    agent_id: uuid.UUID, ctx: Manager, session: SessionDep, settings: SettingsDep, request: Request
) -> SetupOut:
    agent, setup = await _load(session, ctx, agent_id)
    out = await service.setup_out(session, setup, agent, settings, request)
    await session.commit()
    return out


@router.put("/agents/{agent_id}/instant", response_model=SetupOut)
async def update_setup(
    agent_id: uuid.UUID,
    body: SetupUpdate,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> SetupOut:
    agent, setup = await _load(session, ctx, agent_id)
    await service.save_setup(session, ctx, setup, agent, body=body, request=request)
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.post("/agents/{agent_id}/instant/live", response_model=SetupOut)
async def set_live(
    agent_id: uuid.UUID,
    body: LiveIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> SetupOut:
    agent, setup = await _load(session, ctx, agent_id)
    await service.set_live(
        session, ctx, setup, agent, live=body.live, settings=settings, request=request
    )
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.post("/agents/{agent_id}/instant/media", response_model=SetupOut)
async def add_media(
    agent_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    storage: StorageDep,
    redis: RedisDep,
    request: Request,
    file: Annotated[UploadFile, File(description="JPG, PNG or WebP, up to 8 MB")],
    kind: Annotated[str, Form(pattern="^(logo|photo)$")] = "photo",
) -> SetupOut:
    """Add the logo (replaces the old one) or a photo for the lead page. Free."""
    await rate_limit.hit(
        redis, Limit.parse("agent_builder_user", settings.rate_agent_builder_user), str(ctx.user.id)
    )
    agent, setup = await _load(session, ctx, agent_id)
    data = await file.read(media.MAX_UPLOAD_BYTES + 1)
    await service.add_media(
        session, ctx, setup, storage=storage, data=data, kind=kind, request=request
    )
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.delete("/agents/{agent_id}/instant/media/{image_id}", response_model=SetupOut)
async def remove_media(
    agent_id: uuid.UUID,
    image_id: str,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    storage: StorageDep,
    request: Request,
) -> SetupOut:
    agent, setup = await _load(session, ctx, agent_id)
    await service.remove_media(
        session, ctx, setup, storage=storage, image_id=image_id[:40], request=request
    )
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.post("/agents/{agent_id}/instant/media/{image_id}/cover", response_model=SetupOut)
async def make_cover(
    agent_id: uuid.UUID,
    image_id: str,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> SetupOut:
    agent, setup = await _load(session, ctx, agent_id)
    await service.make_cover(session, setup, image_id[:40])
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.post("/agents/{agent_id}/instant/page/build", response_model=SetupOut)
async def build_page(
    agent_id: uuid.UUID,
    body: BuildPageIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    request: Request,
) -> SetupOut:
    await rate_limit.hit(
        redis, Limit.parse("agent_builder_user", settings.rate_agent_builder_user), str(ctx.user.id)
    )
    agent, setup = await _load(session, ctx, agent_id)
    await service.build_page(
        session,
        ctx,
        setup,
        agent,
        llm=_builder(request),
        settings=settings,
        notes=body.notes,
        request=request,
        brief=body.brief.model_dump() if body.brief else None,
    )
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.post("/agents/{agent_id}/instant/page/edit", response_model=SetupOut)
async def edit_page(
    agent_id: uuid.UUID,
    body: EditPageIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    request: Request,
) -> SetupOut:
    await rate_limit.hit(
        redis, Limit.parse("agent_builder_user", settings.rate_agent_builder_user), str(ctx.user.id)
    )
    agent, setup = await _load(session, ctx, agent_id)
    await service.edit_page(
        session, ctx, setup, agent, llm=_builder(request), change=body.request, request=request
    )
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.post("/agents/{agent_id}/instant/key", response_model=SetupOut)
async def rotate_key(
    agent_id: uuid.UUID, ctx: Manager, session: SessionDep, settings: SettingsDep, request: Request
) -> SetupOut:
    agent, setup = await _load(session, ctx, agent_id)
    await service.rotate_key(session, setup)
    record(
        session,
        action=actions.INSTANT_KEY_ROTATED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )
    await session.commit()
    return await service.setup_out(session, setup, agent, settings, request)


@router.post("/agents/{agent_id}/instant/test-lead", response_model=LeadOut, status_code=201)
async def test_lead(
    agent_id: uuid.UUID,
    body: TestLeadIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    request: Request,
) -> LeadOut:
    await rate_limit.hit(
        redis, Limit.parse("instant_ip", settings.rate_instant_ip), f"user:{ctx.user.id}"
    )
    agent, setup = await _load(session, ctx, agent_id)
    lead = await service.intake(
        session,
        settings,
        setup,
        source="test",
        name=body.name,
        phone=body.phone,
        consent=body.consent,
        consent_text="",
        fields={},
    )
    await session.commit()
    rows = await service.list_leads(session, ctx.organization_id, agent.id, lead_id=lead.id)
    return rows[0]


@router.post("/agents/{agent_id}/instant/leads/{lead_id}/call", response_model=LeadOut)
async def call_lead(
    agent_id: uuid.UUID,
    lead_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> LeadOut:
    """Call a held lead (or one saved while not live) now, or when calling hours open."""
    agent, setup = await _load(session, ctx, agent_id)
    lead = await service.call_now(session, ctx, setup, lead_id, settings=settings, request=request)
    await session.commit()
    rows = await service.list_leads(session, ctx.organization_id, agent.id, lead_id=lead.id)
    return rows[0]


@router.get("/agents/{agent_id}/instant/leads", response_model=list[LeadOut])
async def agent_leads(
    agent_id: uuid.UUID,
    ctx: Viewer,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[LeadOut]:
    agent = await get_agent(session, ctx, agent_id)
    return await service.list_leads(session, ctx.organization_id, agent.id, limit)


@router.get("/instant/leads", response_model=list[LeadOut])
async def all_leads(
    ctx: Viewer, session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 100
) -> list[LeadOut]:
    return await service.list_leads(session, ctx.organization_id, None, limit)


# ---------- public ----------


async def _limits(
    redis: Any, settings: ApiSettings, request: Request, setup: InstantSetup, *, per_ip: bool
) -> None:
    """Per agent always. Per visitor IP only for the public page: the lead address is called
    by the owner's own server or CRM, which sends every lead from one IP."""
    if per_ip:
        await rate_limit.hit(
            redis, Limit.parse("instant_ip", settings.rate_instant_ip), _ip(request)
        )
    await rate_limit.hit(
        redis, Limit.parse("instant_agent", settings.rate_instant_agent), str(setup.id)
    )


async def _payload(request: Request) -> dict[str, Any]:
    """JSON or a normal form, at most MAX_BODY bytes (also when sent without a length)."""
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        raise AppError("payload_too_large", "The lead is too large.", 413)
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            raise AppError("payload_too_large", "The lead is too large.", 413)
    kind = request.headers.get("content-type", "")
    if "application/json" in kind:
        try:
            data = json.loads(raw or b"null")
        except ValueError as e:
            raise AppError("invalid_json", "The body is not valid JSON.", 400) from e
        if not isinstance(data, dict):
            raise AppError("invalid_json", "Send one JSON object.", 400)
        return data
    if "multipart/" in kind:
        raise AppError("unsupported_body", "Send JSON or a normal (urlencoded) form.", 415)
    pairs = parse_qsl(raw.decode("utf-8", "replace"), keep_blank_values=True)
    return dict(pairs[:100])


@public.post("/api/v1/leads/{key}", response_model=LeadAccepted, status_code=202)
async def intake_hook(
    key: str, session: SessionDep, settings: SettingsDep, redis: RedisDep, request: Request
) -> LeadAccepted:
    """For the owner's own site / form tool. Needs `phone` and `consent: true`."""
    setup = await service.resolve(session, key[:48], "intake")
    if setup is None:
        raise AppError("not_found", "Unknown lead address.", 404)
    await _limits(redis, settings, request, setup, per_ip=False)
    data = await _payload(request)
    name, phone, consent, consent_text, fields = service.parse_payload(data)
    lead = await service.intake(
        session,
        settings,
        setup,
        source="webhook",
        name=name,
        phone=phone,
        consent=consent,
        consent_text=consent_text,
        fields=fields,
        ip=_ip(request),
    )
    await session.commit()
    return LeadAccepted(status=lead.status)  # type: ignore[arg-type]


def _html(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        body,
        status_code=status,
        headers={
            "Content-Security-Policy": pages.CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )


@public.get("/p/{slug}")
async def show_page(slug: str, session: SessionDep, settings: SettingsDep) -> Response:
    setup = await service.resolve(session, slug[:48], "page")
    if setup is None:
        return _html(pages.render_message("Page not found", "This page doesn't exist."), 404)
    return _html(await _render(session, settings, setup))


@public.get("/p/{slug}/img/{image_id}")
async def page_image(
    slug: str, image_id: str, session: SessionDep, storage: StorageDep
) -> Response:
    """A picture on a lead page: only while the page lists it."""
    image_id = image_id.removesuffix(".webp")[:40]
    setup = await service.resolve(session, slug[:48], "page")
    if setup is None or image_id not in media.ids(setup.media):
        return Response(status_code=404)
    try:
        data = await asyncio.to_thread(
            storage.get_bytes, media.key(setup.organization_id, setup.agent_id, image_id)
        )
    except StorageError:
        return Response(status_code=404)
    return Response(
        data,
        media_type="image/webp",
        headers={
            "Cache-Control": "public, max-age=86400, immutable",  # ids never change content
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


async def _call_text(session: AsyncSession, settings: ApiSettings, setup: InstantSetup) -> str:
    """What the page may promise right now ("" = leads are only saved: no call promised)."""
    now = datetime.now(UTC)
    with session.no_autoflush:
        call_at = await service.page_call_at(session, settings, setup, now)
    return pages.when_text(call_at, now)


async def _render(
    session: AsyncSession,
    settings: ApiSettings,
    setup: InstantSetup,
    error: str = "",
    values: dict[str, str] | None = None,
) -> str:
    call = await _call_text(session, settings, setup)
    with session.no_autoflush:
        times = await service.page_times(session, settings, setup)
    page = setup.page if setup.source_mode == "page" else None
    return pages.render_page(
        page,
        call=call,
        times=times,
        attempts=setup.max_attempts,
        privacy_url=f"{settings.web_base_url.rstrip('/')}/privacy",
        business=setup.business_name,
        consent_text=setup.consent_text,
        error=error,
        values=values,
        action=f"/p/{setup.slug}/lead",
        media=media.current(setup.media) if page else None,
        img_base=f"/p/{setup.slug}/img/",
    )


@public.post("/p/{slug}/lead")
async def page_lead(
    slug: str, session: SessionDep, settings: SettingsDep, redis: RedisDep, request: Request
) -> Response:
    setup = await service.resolve(session, slug[:48], "page")
    if setup is None:
        return _html(pages.render_message("Page not found", "This page doesn't exist."), 404)
    data = await _payload(request)
    if str(data.get("website") or "").strip():  # the hidden bot trap was filled in
        return _html(pages.render_message("Thank you", pages.SAVED))
    name, phone, consent, _, fields = service.parse_payload(data)
    typed = {k: str(data.get(k) or "")[:500] for k in ("question", *pages.FORM_FIELDS)}
    typed |= {"name": name, "phone": phone, "consent": "yes" if consent else ""}
    try:
        await _limits(redis, settings, request, setup, per_ip=True)
    except AppError as e:
        return _html(await _render(session, settings, setup, e.message, typed), 429)
    page = setup.page or {}
    # Readable names for the lead list: the page's own question, and the chosen extra fields.
    labels = {f: pages.FORM_FIELDS[f] for f in page.get("form_fields") or []}
    if (page.get("question") or {}).get("label"):
        labels["question"] = page["question"]["label"][:40]
    fields = {labels.get(k, k): v for k, v in fields.items() if v.strip()}
    try:
        lead = await service.intake(
            session,
            settings,
            setup,
            source="page",
            name=name,
            phone=phone,
            consent=consent,
            consent_text=setup.consent_text,
            fields=fields,
            ip=_ip(request),
        )
    except AppError as e:
        msg = (
            "Please enter a valid Indian mobile number."
            if e.code == "invalid_phone"
            else "Please tick the box to agree to the call."
            if e.code == "consent_missing"
            else "Something went wrong. Please try again."
        )
        # Render before the rollback: a rollback expires the loaded setup.
        bad = {"invalid_phone": "phone", "consent_missing": "consent"}.get(e.code, "")
        body = await _render(session, settings, setup, msg, {**typed, "bad": bad})
        await session.rollback()
        return _html(body, 422)
    now, slot = datetime.now(UTC), pages.chosen_slot(typed["best_time"])
    call_at = await service.promised_at(session, settings, setup, lead, slot=slot, now=now)
    text = pages.thanks_text(pages.when_text(call_at, now), setup.business_name)
    await session.commit()
    accent = pages.ACCENTS.get(page.get("accent", ""), pages.ACCENTS["violet"])
    style = page.get("style") or "fresh"
    return _html(pages.render_message("Thank you", text, accent, style))
