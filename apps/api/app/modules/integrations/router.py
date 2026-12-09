"""Webhooks and integrations API (Phase 9). Admin+ for everything: these send the org's data
out of vkata. No response ever contains a stored credential: a webhook signing secret is
shown once (when created or rotated) and OAuth tokens never leave the server.

Webhooks
- GET    /webhooks/endpoints
- POST   /webhooks/endpoints                       -> includes `secret` (once)
- PATCH  /webhooks/endpoints/{id}                  url, description, events, active
- DELETE /webhooks/endpoints/{id}
- POST   /webhooks/endpoints/{id}/rotate-secret    -> includes `secret` (once)
- POST   /webhooks/endpoints/{id}/test             queue a `webhook.test` delivery
- GET    /webhooks/deliveries                      the delivery log (endpoints and integrations)
- POST   /webhooks/deliveries/{id}/replay          send the same event again

Integrations
- GET    /integrations                             what can be connected, and its state
- POST   /integrations/google-sheets/connect       -> {authorize_url}
- GET    /integrations/google-sheets/callback      Google redirects the browser here (no auth
                                                   header: the single-use state proves who)
- PATCH  /integrations/google-sheets               events, include_phone
- DELETE /integrations/google-sheets               revoke at Google, delete our tokens
"""

from __future__ import annotations

import json
import logging
import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, select

from app.api.deps import Admin, OutboundHttpDep, RedisDep, SessionDep, SettingsDep
from app.core.crypto import decrypt, encrypt
from app.core.errors import AppError
from app.database.tenant import set_tenant
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.integrations import events, google_sheets
from app.modules.integrations.models import (
    Integration,
    OutboundDelivery,
    WebhookEndpoint,
)
from app.modules.integrations.signing import UnsafeUrl, check_url_shape, hint, new_secret
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role

log = logging.getLogger(__name__)
router = APIRouter(tags=["integrations"])

MAX_ENDPOINTS = 10
EventType = Literal["call.completed", "call.analyzed", "followup.created"]


# ---------- schemas ----------


class EndpointOut(BaseModel):
    id: uuid.UUID
    url: str
    description: str
    events: list[str]
    active: bool
    secret_hint: str
    created_at: datetime
    last_delivery_status: str | None = None
    last_delivery_at: datetime | None = None


class EndpointCreated(EndpointOut):
    secret: str = Field(description="The signing secret. Shown only now: store it safely.")


class EndpointIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=2000)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    events: list[EventType] = Field(min_length=1)

    @field_validator("events")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        return sorted(set(v))


class EndpointPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=2000)]
        | None
    ) = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = (
        None
    )
    events: list[EventType] | None = Field(default=None, min_length=1)
    active: bool | None = None


class DeliveryOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    target: str
    endpoint_id: uuid.UUID | None
    integration_id: uuid.UUID | None
    status: str
    attempts: int
    next_attempt_at: datetime | None
    last_status_code: int | None
    last_error: str | None
    response_ms: int | None
    delivered_at: datetime | None
    replay_of: uuid.UUID | None
    created_at: datetime
    call_id: str | None
    followup_id: str | None


class DeliveryPage(BaseModel):
    items: list[DeliveryOut]
    total: int
    page: int
    page_size: int


class IntegrationOut(BaseModel):
    kind: str
    title: str
    description: str
    available: bool
    unavailable_reason: str | None
    status: str
    account_email: str | None
    spreadsheet_url: str | None
    include_phone: bool
    events: list[str]
    last_error: str | None
    last_delivery_at: datetime | None
    connected_at: datetime | None


class ConnectOut(BaseModel):
    authorize_url: str


class IntegrationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[EventType] | None = Field(default=None, min_length=1)
    include_phone: bool | None = None


# ---------- webhooks ----------


def _check_url(url: str, settings_allow: bool) -> str:
    try:
        return check_url_shape(url, allow_private=settings_allow)
    except UnsafeUrl as e:
        raise AppError("invalid_url", str(e), 422, {"field": "url"}) from e


async def _endpoint(session: SessionDep, ctx: Admin, endpoint_id: uuid.UUID) -> WebhookEndpoint:
    e = await session.get(WebhookEndpoint, endpoint_id)
    if e is None or e.organization_id != ctx.organization_id:
        raise AppError("not_found", "Webhook endpoint not found", 404)
    return e


def _endpoint_out(e: WebhookEndpoint, last: OutboundDelivery | None = None) -> EndpointOut:
    return EndpointOut(
        id=e.id,
        url=e.url,
        description=e.description,
        events=list(e.events),
        active=e.active,
        secret_hint=e.secret_hint,
        created_at=e.created_at,
        last_delivery_status=last.status if last else None,
        last_delivery_at=(last.delivered_at or last.updated_at) if last else None,
    )


@router.get("/webhooks/endpoints", response_model=list[EndpointOut])
async def list_endpoints(ctx: Admin, session: SessionDep) -> list[EndpointOut]:
    rows = (
        await session.execute(
            select(WebhookEndpoint)
            .where(WebhookEndpoint.organization_id == ctx.organization_id)
            .order_by(WebhookEndpoint.created_at)
        )
    ).scalars()
    out = []
    for e in rows:
        last = await session.scalar(
            select(OutboundDelivery)
            .where(OutboundDelivery.endpoint_id == e.id)
            .order_by(OutboundDelivery.created_at.desc())
            .limit(1)
        )
        out.append(_endpoint_out(e, last))
    return out


@router.post("/webhooks/endpoints", response_model=EndpointCreated, status_code=201)
async def create_endpoint(
    body: EndpointIn, ctx: Admin, session: SessionDep, settings: SettingsDep, request: Request
) -> EndpointCreated:
    count = await session.scalar(
        select(func.count())
        .select_from(WebhookEndpoint)
        .where(WebhookEndpoint.organization_id == ctx.organization_id)
    )
    if int(count or 0) >= MAX_ENDPOINTS:
        raise AppError("too_many_endpoints", f"At most {MAX_ENDPOINTS} webhook endpoints.", 409)
    url = _check_url(body.url, settings.webhook_allow_private_urls)
    secret = new_secret()
    e = WebhookEndpoint(
        organization_id=ctx.organization_id,
        url=url,
        description=body.description,
        events=list(body.events),
        secret_encrypted=encrypt(settings, secret),
        secret_hint=hint(secret),
        active=True,
        created_by=ctx.user.id,
    )
    session.add(e)
    await session.flush()
    record(
        session, action=actions.WEBHOOK_ENDPOINT_CREATED, entity_type="webhook_endpoint",
        entity_id=e.id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        after={"url": url, "events": list(body.events)}, request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(e)
    return EndpointCreated(**_endpoint_out(e).model_dump(), secret=secret)


@router.patch("/webhooks/endpoints/{endpoint_id}", response_model=EndpointOut)
async def update_endpoint(
    endpoint_id: uuid.UUID,
    body: EndpointPatch,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> EndpointOut:
    e = await _endpoint(session, ctx, endpoint_id)
    before = {"url": e.url, "events": list(e.events), "active": e.active}
    if body.url is not None:
        e.url = _check_url(body.url, settings.webhook_allow_private_urls)
    if body.description is not None:
        e.description = body.description
    if body.events is not None:
        e.events = sorted(set(body.events))
    if body.active is not None:
        e.active = body.active
    record(
        session, action=actions.WEBHOOK_ENDPOINT_UPDATED, entity_type="webhook_endpoint",
        entity_id=e.id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        before=before, after={"url": e.url, "events": list(e.events), "active": e.active},
        request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(e)
    return _endpoint_out(e)


@router.delete("/webhooks/endpoints/{endpoint_id}", status_code=204)
async def delete_endpoint(
    endpoint_id: uuid.UUID, ctx: Admin, session: SessionDep, request: Request
) -> None:
    e = await _endpoint(session, ctx, endpoint_id)
    record(
        session, action=actions.WEBHOOK_ENDPOINT_DELETED, entity_type="webhook_endpoint",
        entity_id=e.id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        before={"url": e.url}, request=request,
    )  # fmt: skip
    await session.delete(e)  # its deliveries go with it (CASCADE)
    await session.commit()


@router.post("/webhooks/endpoints/{endpoint_id}/rotate-secret", response_model=EndpointCreated)
async def rotate_secret(
    endpoint_id: uuid.UUID, ctx: Admin, session: SessionDep, settings: SettingsDep, request: Request
) -> EndpointCreated:
    e = await _endpoint(session, ctx, endpoint_id)
    secret = new_secret()
    e.secret_encrypted = encrypt(settings, secret)
    e.secret_hint = hint(secret)
    record(
        session, action=actions.WEBHOOK_SECRET_ROTATED, entity_type="webhook_endpoint",
        entity_id=e.id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(e)
    return EndpointCreated(**_endpoint_out(e).model_dump(), secret=secret)


@router.post("/webhooks/endpoints/{endpoint_id}/test", response_model=DeliveryOut, status_code=202)
async def test_endpoint(endpoint_id: uuid.UUID, ctx: Admin, session: SessionDep) -> DeliveryOut:
    e = await _endpoint(session, ctx, endpoint_id)
    d = await events.test_event(session, e, datetime.now(UTC))
    await session.commit()
    await session.refresh(d)
    return _delivery_out(d, e.url)


def _delivery_out(d: OutboundDelivery, target: str) -> DeliveryOut:
    refs = d.payload or {}
    return DeliveryOut(
        id=d.id,
        event_id=d.event_id,
        event_type=d.event_type,
        target=target,
        endpoint_id=d.endpoint_id,
        integration_id=d.integration_id,
        status=d.status,
        attempts=d.attempts,
        next_attempt_at=d.next_attempt_at,
        last_status_code=d.last_status_code,
        last_error=d.last_error,
        response_ms=d.response_ms,
        delivered_at=d.delivered_at,
        replay_of=d.replay_of,
        created_at=d.created_at,
        call_id=refs.get("call_id"),
        followup_id=refs.get("followup_id"),
    )


@router.get("/webhooks/deliveries", response_model=DeliveryPage)
async def list_deliveries(
    ctx: Admin,
    session: SessionDep,
    endpoint_id: uuid.UUID | None = None,
    integration_id: uuid.UUID | None = None,
    status: Literal["pending", "retrying", "succeeded", "failed"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> DeliveryPage:
    where = [OutboundDelivery.organization_id == ctx.organization_id]
    if endpoint_id:
        where.append(OutboundDelivery.endpoint_id == endpoint_id)
    if integration_id:
        where.append(OutboundDelivery.integration_id == integration_id)
    if status:
        where.append(OutboundDelivery.status == status)
    total = await session.scalar(select(func.count()).select_from(OutboundDelivery).where(*where))
    rows = (
        await session.execute(
            select(OutboundDelivery, WebhookEndpoint.url, Integration.kind)
            .outerjoin(WebhookEndpoint, WebhookEndpoint.id == OutboundDelivery.endpoint_id)
            .outerjoin(Integration, Integration.id == OutboundDelivery.integration_id)
            .where(*where)
            .order_by(OutboundDelivery.created_at.desc(), OutboundDelivery.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return DeliveryPage(
        items=[
            _delivery_out(d, url or (google_sheets.TITLE if kind == google_sheets.KIND else "?"))
            for d, url, kind in rows
        ],
        total=int(total or 0),
        page=page,
        page_size=page_size,
    )


@router.post(
    "/webhooks/deliveries/{delivery_id}/replay", response_model=DeliveryOut, status_code=202
)
async def replay_delivery(
    delivery_id: uuid.UUID, ctx: Admin, session: SessionDep, request: Request
) -> DeliveryOut:
    old = await session.get(OutboundDelivery, delivery_id)
    if old is None or old.organization_id != ctx.organization_id:
        raise AppError("not_found", "Delivery not found", 404)
    if old.status in ("pending", "retrying"):
        raise AppError("delivery_in_progress", "This delivery is still being tried.", 409)
    target = "?"
    if old.endpoint_id:
        e = await session.get(WebhookEndpoint, old.endpoint_id)
        if e is None or not e.active:
            raise AppError("endpoint_inactive", "Turn the endpoint on to replay.", 409)
        target = e.url
    else:
        i = await session.get(Integration, old.integration_id)
        if i is None or i.status == "disconnected":
            raise AppError("integration_disconnected", "Reconnect the integration first.", 409)
        target = google_sheets.TITLE
    d = await events.replay(session, old, datetime.now(UTC))
    record(
        session, action=actions.WEBHOOK_DELIVERY_REPLAYED, entity_type="outbound_delivery",
        entity_id=d.id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        after={"replay_of": str(old.id), "event_type": old.event_type}, request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(d)
    return _delivery_out(d, target)


# ---------- integrations ----------


def _integration_out(settings: SettingsDep, row: Integration | None) -> IntegrationOut:
    available = google_sheets.configured(settings)
    connected = row is not None and row.status != "disconnected"
    config = (row.config or {}) if row else {}
    return IntegrationOut(
        kind=google_sheets.KIND,
        title=google_sheets.TITLE,
        description="Adds a row to a Google Sheet for every analysed call: outcome, intent, "
        "sentiment, summary.",
        available=available,
        unavailable_reason=None
        if available
        else "Not set up on this server: add GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET "
        "to .env (see docs/integrations.md).",
        status=row.status if row else "disconnected",
        account_email=row.account_email if connected and row else None,
        spreadsheet_url=str(config.get("spreadsheet_url"))
        if connected and config.get("spreadsheet_url")
        else None,
        include_phone=bool(config.get("include_phone", False)),
        events=list(row.events) if row else list(google_sheets.DEFAULT_EVENTS),
        last_error=row.last_error if row else None,
        last_delivery_at=row.last_delivery_at if row else None,
        connected_at=row.updated_at if connected and row else None,
    )


async def _sheets_row(session: SessionDep, org_id: uuid.UUID) -> Integration | None:
    return await session.scalar(
        select(Integration).where(
            Integration.organization_id == org_id, Integration.kind == google_sheets.KIND
        )
    )


@router.get("/integrations", response_model=list[IntegrationOut])
async def list_integrations(
    ctx: Admin, session: SessionDep, settings: SettingsDep
) -> list[IntegrationOut]:
    return [_integration_out(settings, await _sheets_row(session, ctx.organization_id))]


@router.post("/integrations/google-sheets/connect", response_model=ConnectOut)
async def connect_sheets(ctx: Admin, settings: SettingsDep, redis: RedisDep) -> ConnectOut:
    if not google_sheets.configured(settings):
        raise AppError(
            "integration_not_configured",
            "Google Sheets isn't set up on this server (GOOGLE_OAUTH_CLIENT_ID/SECRET).",
            409,
        )
    state = secrets.token_urlsafe(32)
    verifier, challenge = google_sheets.pkce_pair()
    await redis.set(
        google_sheets.STATE_PREFIX + state,
        json.dumps(
            {"org": str(ctx.organization_id), "user": str(ctx.user.id), "verifier": verifier}
        ),
        ex=google_sheets.STATE_TTL_S,
    )
    return ConnectOut(authorize_url=google_sheets.authorize_url(settings, state, challenge))


def _back(settings: SettingsDep, **params: str) -> RedirectResponse:
    return RedirectResponse(
        f"{settings.web_base_url}/integrations?{urlencode(params)}", status_code=303
    )


@router.get("/integrations/google-sheets/callback", include_in_schema=False)
async def sheets_callback(
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    http: OutboundHttpDep,
    request: Request,
    state: str = "",
    code: str = "",
    error: str = "",
) -> RedirectResponse:
    raw = await redis.getdel(google_sheets.STATE_PREFIX + state) if state else None
    if raw is None:
        return _back(settings, error="expired")
    if error or not code:
        return _back(settings, error="denied")
    st = json.loads(raw)
    org_id, user_id = uuid.UUID(st["org"]), uuid.UUID(st["user"])
    await set_tenant(session, org_id=org_id, user_id=user_id)
    member = await session.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id, OrganizationMember.user_id == user_id
        )
    )
    if member is None or not Role(member.role).at_least(Role.ADMIN):
        return _back(settings, error="forbidden")
    now = datetime.now(UTC)
    try:
        tokens = await google_sheets.exchange_code(http, settings, code, st["verifier"], now)
        email = await google_sheets.account_email(http, tokens.access_token)
        sheet = await google_sheets.create_spreadsheet(http, tokens.access_token)
    except Exception as e:
        log.warning("google sheets connect failed", extra={"error_type": type(e).__name__})
        return _back(settings, error="google")
    row = await _sheets_row(session, org_id)
    if row is None:
        row = Integration(
            organization_id=org_id,
            kind=google_sheets.KIND,
            events=list(google_sheets.DEFAULT_EVENTS),
        )
        session.add(row)
    row.status = "connected"
    row.credentials_encrypted = encrypt(settings, tokens.dump())
    row.account_email = email
    row.config = {**(row.config or {}), **sheet}
    row.last_error = None
    row.connected_by = user_id
    row.updated_at = now
    await session.flush()
    record(
        session, action=actions.INTEGRATION_CONNECTED, entity_type="integration",
        entity_id=row.id, organization_id=org_id, actor_user_id=user_id,
        after={"kind": google_sheets.KIND}, request=request,
    )  # fmt: skip
    await session.commit()
    return _back(settings, connected=google_sheets.KIND)


@router.patch("/integrations/google-sheets", response_model=IntegrationOut)
async def update_sheets(
    body: IntegrationPatch, ctx: Admin, session: SessionDep, settings: SettingsDep, request: Request
) -> IntegrationOut:
    row = await _sheets_row(session, ctx.organization_id)
    if row is None or row.status == "disconnected":
        raise AppError("integration_disconnected", "Connect Google Sheets first.", 409)
    if body.events is not None:
        row.events = sorted(set(body.events))
    if body.include_phone is not None:
        row.config = {**(row.config or {}), "include_phone": body.include_phone}
    record(
        session, action=actions.INTEGRATION_UPDATED, entity_type="integration", entity_id=row.id,
        organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        after={"events": list(row.events), "include_phone": row.config.get("include_phone")},
        request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return _integration_out(settings, row)


@router.delete("/integrations/google-sheets", response_model=IntegrationOut)
async def disconnect_sheets(
    ctx: Admin, session: SessionDep, settings: SettingsDep, http: OutboundHttpDep, request: Request
) -> IntegrationOut:
    row = await _sheets_row(session, ctx.organization_id)
    if row is None:
        return _integration_out(settings, None)
    if row.credentials_encrypted:
        try:
            tokens = google_sheets.Tokens.load(decrypt(settings, row.credentials_encrypted))
            await google_sheets.revoke(http, tokens.refresh_token)
        except Exception:
            log.warning("google token revoke failed")
    row.status = "disconnected"
    row.credentials_encrypted = None
    row.account_email = None
    record(
        session, action=actions.INTEGRATION_DISCONNECTED, entity_type="integration",
        entity_id=row.id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        after={"kind": google_sheets.KIND}, request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return _integration_out(settings, row)
