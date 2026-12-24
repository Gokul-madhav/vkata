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
- POST   /integrations/google-sheets/connect       client_id, client_secret (the business's own
                                                   Google client; leave out to use the saved one)
                                                   -> {authorize_url}
- POST   /integrations/google-calendar/connect     the same
- GET    /integrations/google-sheets/callback      Google redirects the browser here, for both
                                                   (no auth header: the single-use state proves who)
- POST   /integrations/slack/connect               webhook_url; posts a hello message
- POST   /integrations/hubspot/connect             access_token (a HubSpot service key)
- POST   /integrations/whatsapp/connect            phone_number_id, waba_id, access_token
- GET    /integrations/whatsapp/templates          approved templates that can be used
- PUT    /integrations/whatsapp/messages           which messages are on, and their templates
- POST   /integrations/whatsapp/test               send one message with sample values to the team
- PATCH  /integrations/{google-sheets|slack}       events, include_phone
- DELETE /integrations/{kind}                      disconnect: delete our copy of the access
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
)
from sqlalchemy import func, select

from app.api.deps import Admin, OrgContext, OutboundHttpDep, RedisDep, SessionDep, SettingsDep
from app.common.phones import InvalidPhone, normalize_in
from app.core.crypto import decrypt, encrypt
from app.core.errors import AppError
from app.database.tenant import set_tenant
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.integrations import (
    events,
    google_calendar,
    google_sheets,
    hubspot,
    slack,
    whatsapp,
)
from app.modules.integrations.connectors import ConnectorError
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
EventType = Literal[
    "call.completed",
    "call.analyzed",
    "call.missed",
    "lead.interested",
    "followup.created",
    "information.requested",
    "appointment.booked",
    "appointment.updated",
]
SHEET_EVENTS = {"call.completed", "call.analyzed", "followup.created"}  # its columns fit these
# In the order the page shows them: kind -> (title, what it does).
APPS: dict[str, tuple[str, str]] = {
    google_sheets.KIND: (
        google_sheets.TITLE,
        "Adds a row to a Google Sheet for every analysed call: outcome, intent, sentiment, "
        "summary.",
    ),
    google_calendar.KIND: (
        google_calendar.TITLE,
        "Copies bookings made in Vakta to your Google Calendar.",
    ),
    whatsapp.KIND: (
        whatsapp.TITLE,
        "Sends WhatsApp messages from your own WhatsApp Business number.",
    ),
    slack.KIND: (slack.TITLE, "Posts leads, follow-ups and bookings to a Slack channel."),
    hubspot.KIND: (
        hubspot.TITLE,
        "Adds people you talked to, and a note with the call result, to HubSpot.",
    ),
}
GOOGLE_KINDS = (google_sheets.KIND, google_calendar.KIND)
AppSlug = Literal["google-sheets", "google-calendar", "whatsapp", "slack", "hubspot"]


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


Digits = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{5,25}$")]
MessageName = Literal["details", "appointment", "missed", "team"]


class WhatsAppMessage(BaseModel):
    """`params` fills {{1}}, {{2}}… in order: a field name, or "text:" and fixed words."""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    template: Annotated[str, StringConstraints(max_length=512)] = ""
    language: Annotated[str, StringConstraints(max_length=20)] = ""
    params: list[Annotated[str, StringConstraints(max_length=300)]] = Field(
        default_factory=list, max_length=20
    )


class WhatsAppMessages(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: dict[MessageName, WhatsAppMessage]
    team_number: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] = ""
    opt_in_confirmed: bool = False


class WhatsAppState(WhatsAppMessages):
    phone_number: str
    verified_name: str
    fields: dict[str, list[str]]


class WhatsAppConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone_number_id: Digits
    waba_id: Digits
    access_token: SecretStr = Field(min_length=20, max_length=2000)


class WhatsAppTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: MessageName


class TemplateOut(BaseModel):
    name: str
    language: str
    text: str
    blanks: int


class SlackConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    webhook_url: SecretStr = Field(max_length=300)


class HubSpotConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_token: SecretStr = Field(min_length=10, max_length=500)


class GoogleConnect(BaseModel):
    """The business's own OAuth client. Both empty: the one already saved for Sheets or Calendar."""

    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(default="", max_length=200)
    client_secret: SecretStr = Field(default=SecretStr(""), max_length=200)


class IntegrationOut(BaseModel):
    id: uuid.UUID | None  # for the delivery log's filter; None = never connected
    kind: str
    title: str
    description: str
    status: str
    account_email: str | None
    spreadsheet_url: str | None
    include_phone: bool
    events: list[str]
    last_error: str | None
    last_delivery_at: datetime | None
    connected_at: datetime | None
    whatsapp: WhatsAppState | None = None
    redirect_url: str | None = None  # Google apps: the address to add to the OAuth client
    has_client: bool = False  # Google apps: a client is saved, so connecting needs no keys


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


def _need_confirmed_email(ctx: OrgContext) -> None:
    """Customer data goes out through these. Somebody who typed another person's email at sign-up
    must not leave a door open that stays when the real owner takes the account back."""
    if ctx.user.email_verified_at is None:
        raise AppError(
            "email_not_verified", "Confirm your email address before connecting other apps.", 403
        )


@router.post("/webhooks/endpoints", response_model=EndpointCreated, status_code=201)
async def create_endpoint(
    body: EndpointIn, ctx: Admin, session: SessionDep, settings: SettingsDep, request: Request
) -> EndpointCreated:
    _need_confirmed_email(ctx)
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
            _delivery_out(d, url or (APPS[kind][0] if kind in APPS else "?"))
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
        target = APPS[i.kind][0]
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


def _whatsapp_state(config: dict[str, Any]) -> WhatsAppState:
    saved = config.get("messages") or {}
    return WhatsAppState(
        messages={k: WhatsAppMessage.model_validate(saved.get(k) or {}) for k in MESSAGE_NAMES},
        team_number=str(config.get("team_number") or ""),
        opt_in_confirmed=bool(config.get("opt_in_confirmed")),
        phone_number=str(config.get("display_phone_number") or ""),
        verified_name=str(config.get("verified_name") or ""),
        fields={k: list(v) for k, v in whatsapp.FIELDS.items()},
    )


MESSAGE_NAMES: tuple[MessageName, ...] = ("details", "appointment", "missed", "team")


def _integration_out(
    settings: SettingsDep, kind: str, row: Integration | None, *, has_client: bool = False
) -> IntegrationOut:
    connected = row is not None and row.status != "disconnected"
    config = (row.config or {}) if row else {}
    title, description = APPS[kind]
    defaults = {
        google_sheets.KIND: google_sheets.DEFAULT_EVENTS,
        slack.KIND: slack.DEFAULT_EVENTS,
        google_calendar.KIND: google_calendar.EVENTS,
        hubspot.KIND: hubspot.EVENTS,
    }
    return IntegrationOut(
        id=row.id if row else None,
        kind=kind,
        title=title,
        description=description,
        status=row.status if row else "disconnected",
        account_email=row.account_email if connected and row else None,
        spreadsheet_url=str(config.get("spreadsheet_url"))
        if connected and config.get("spreadsheet_url")
        else None,
        include_phone=bool(config.get("include_phone", False)),
        events=list(row.events) if row else list(defaults.get(kind, [])),
        last_error=row.last_error if row else None,
        last_delivery_at=row.last_delivery_at if row else None,
        connected_at=row.updated_at if connected and row else None,
        whatsapp=_whatsapp_state(config) if connected and kind == whatsapp.KIND else None,
        redirect_url=settings.google_oauth_redirect_url if kind in GOOGLE_KINDS else None,
        has_client=has_client,
    )


async def _row(session: SessionDep, org_id: uuid.UUID, kind: str) -> Integration | None:
    row: Integration | None = await session.scalar(
        select(Integration).where(Integration.organization_id == org_id, Integration.kind == kind)
    )
    return row


async def _connected(session: SessionDep, org_id: uuid.UUID, kind: str) -> Integration:
    row = await _row(session, org_id, kind)
    if row is None or row.status == "disconnected":
        raise AppError("integration_disconnected", f"Connect {APPS[kind][0]} first.", 409)
    return row


async def _save_connected(
    session: SessionDep,
    request: Request,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    kind: str,
    secret: str,
    events: list[str],
    config: dict[str, Any],
    account: str | None = None,
    settings: SettingsDep,
) -> Integration:
    """New or connected again: earlier choices (events, messages) are kept. Commits."""
    row = await _row(session, org_id, kind)
    if row is None:
        row = Integration(organization_id=org_id, kind=kind, events=list(events))
        session.add(row)
    row.status = "connected"
    row.credentials_encrypted = encrypt(settings, secret)
    row.account_email = account
    row.config = {**(row.config or {}), **config}
    row.last_error = None
    row.connected_by = user_id
    row.updated_at = datetime.now(UTC)
    await session.flush()
    record(
        session, action=actions.INTEGRATION_CONNECTED, entity_type="integration",
        entity_id=row.id, organization_id=org_id, actor_user_id=user_id,
        after={"kind": kind}, request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return row


def _refused(e: ConnectorError) -> AppError:
    return AppError("integration_refused", str(e), 422)


@router.get("/integrations", response_model=list[IntegrationOut])
async def list_integrations(
    ctx: Admin, session: SessionDep, settings: SettingsDep
) -> list[IntegrationOut]:
    found = await session.scalars(
        select(Integration).where(Integration.organization_id == ctx.organization_id)
    )
    rows = {row.kind: row for row in found}
    saved = any(k in rows and rows[k].credentials_encrypted for k in GOOGLE_KINDS)
    return [
        _integration_out(settings, kind, rows.get(kind), has_client=saved and kind in GOOGLE_KINDS)
        for kind in APPS
    ]


# ---- Slack, HubSpot, WhatsApp: the admin pastes a key, checked before it is saved ----


@router.post("/integrations/slack/connect", response_model=IntegrationOut)
async def connect_slack(
    body: SlackConnect,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    http: OutboundHttpDep,
    request: Request,
) -> IntegrationOut:
    _need_confirmed_email(ctx)
    url = body.webhook_url.get_secret_value().strip()
    if not re.fullmatch(slack.URL_PATTERN, url):
        raise AppError(
            "invalid_webhook_url",
            "Paste the link from Slack. It starts with https://hooks.slack.com/services/",
            422,
        )
    try:
        await slack.post(http, url, "Vakta is connected. Updates will appear in this channel.")
    except ConnectorError as e:
        raise _refused(e) from e
    row = await _save_connected(
        session, request, org_id=ctx.organization_id, user_id=ctx.user.id, kind=slack.KIND,
        secret=url, events=slack.DEFAULT_EVENTS, config={}, settings=settings,
    )  # fmt: skip
    return _integration_out(settings, slack.KIND, row)


@router.post("/integrations/hubspot/connect", response_model=IntegrationOut)
async def connect_hubspot(
    body: HubSpotConnect,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    http: OutboundHttpDep,
    request: Request,
) -> IntegrationOut:
    _need_confirmed_email(ctx)
    token = _token(body.access_token)
    try:
        await hubspot.verify(http, token)
    except ConnectorError as e:
        raise _refused(e) from e
    row = await _save_connected(
        session, request, org_id=ctx.organization_id, user_id=ctx.user.id, kind=hubspot.KIND,
        secret=token, events=hubspot.EVENTS, config={}, settings=settings,
    )  # fmt: skip
    return _integration_out(settings, hubspot.KIND, row)


def _token(raw: SecretStr) -> str:
    token = raw.get_secret_value().strip()
    if not re.fullmatch(r"[!-~]+", token):  # it goes into a header
        raise AppError("invalid_token", "The key has spaces or odd characters. Copy it again.", 422)
    return token


@router.post("/integrations/whatsapp/connect", response_model=IntegrationOut)
async def connect_whatsapp(
    body: WhatsAppConnect,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    http: OutboundHttpDep,
    request: Request,
) -> IntegrationOut:
    _need_confirmed_email(ctx)
    token = _token(body.access_token)
    try:
        number = await whatsapp.phone_number(http, token, body.phone_number_id)
        await whatsapp.templates(http, token, body.waba_id)
    except ConnectorError as e:
        raise _refused(e) from e
    row = await _save_connected(
        session, request, org_id=ctx.organization_id, user_id=ctx.user.id, kind=whatsapp.KIND,
        secret=token, events=[], settings=settings,
        config={"phone_number_id": body.phone_number_id, "waba_id": body.waba_id, **number},
    )  # fmt: skip
    return _integration_out(settings, whatsapp.KIND, row)


async def _templates(
    http: httpx.AsyncClient, settings: SettingsDep, row: Integration
) -> list[TemplateOut]:
    try:
        found = await whatsapp.templates(
            http, decrypt(settings, row.credentials_encrypted or ""), str(row.config["waba_id"])
        )
    except ConnectorError as e:
        raise _refused(e) from e
    return [TemplateOut(**t) for t in found]


@router.get("/integrations/whatsapp/templates", response_model=list[TemplateOut])
async def whatsapp_templates(
    ctx: Admin, session: SessionDep, settings: SettingsDep, http: OutboundHttpDep
) -> list[TemplateOut]:
    row = await _connected(session, ctx.organization_id, whatsapp.KIND)
    return await _templates(http, settings, row)


def _check_messages(body: WhatsAppMessages, templates: list[TemplateOut]) -> None:
    by_key = {(t.name, t.language): t for t in templates}
    for name, m in body.messages.items():
        if not m.enabled:
            continue
        t = by_key.get((m.template, m.language))
        if t is None:
            raise AppError("template_not_found", "Choose an approved template.", 422)
        if len(m.params) != t.blanks:
            raise AppError("template_blanks", "Fill every blank of the template.", 422)
        for p in m.params:
            if p.startswith(whatsapp.TEXT_PREFIX):
                if not p.removeprefix(whatsapp.TEXT_PREFIX).strip():
                    raise AppError("template_blanks", "Type the words for the blank.", 422)
            elif p not in whatsapp.FIELDS[name]:
                raise AppError("unknown_field", f"This message can't use {p!r}.", 422)
    to_customers = any(m.enabled and n != "team" for n, m in body.messages.items())
    if to_customers and not body.opt_in_confirmed:
        raise AppError(
            "opt_in_required",
            "Confirm that your customers agreed to get WhatsApp messages from you.",
            422,
        )


@router.put("/integrations/whatsapp/messages", response_model=IntegrationOut)
async def save_whatsapp_messages(
    body: WhatsAppMessages,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    http: OutboundHttpDep,
    request: Request,
) -> IntegrationOut:
    row = await _connected(session, ctx.organization_id, whatsapp.KIND)
    on = [name for name in MESSAGE_NAMES if name in body.messages and body.messages[name].enabled]
    team = ""
    if body.team_number:
        try:
            team = normalize_in(body.team_number)
        except InvalidPhone as e:
            raise AppError("invalid_phone", str(e), 422) from e
    elif "team" in on:
        raise AppError("team_number_required", "Add your team's WhatsApp number.", 422)
    if on:
        _check_messages(body, await _templates(http, settings, row))
    row.config = {
        **(row.config or {}),
        "messages": {k: m.model_dump() for k, m in body.messages.items()},
        "team_number": team,
        "opt_in_confirmed": body.opt_in_confirmed,
    }
    row.events = sorted(e for name in on for e in whatsapp.MESSAGE_EVENTS[name])
    record(
        session, action=actions.INTEGRATION_UPDATED, entity_type="integration", entity_id=row.id,
        organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        after={"kind": whatsapp.KIND, "messages_on": on, "opt_in_confirmed": body.opt_in_confirmed},
        request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return _integration_out(settings, whatsapp.KIND, row)


@router.post("/integrations/whatsapp/test", status_code=204)
async def test_whatsapp(
    body: WhatsAppTest,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    http: OutboundHttpDep,
) -> None:
    """The saved message with sample values, only ever to the team's own number."""
    row = await _connected(session, ctx.organization_id, whatsapp.KIND)
    message = (row.config.get("messages") or {}).get(body.message) or {}
    if not row.config.get("team_number"):
        raise AppError("team_number_required", "Add your team's WhatsApp number.", 422)
    if not message.get("template"):
        raise AppError("template_not_found", "Choose a template and save first.", 422)
    try:
        await whatsapp.send_template(
            http,
            decrypt(settings, row.credentials_encrypted or ""),
            str(row.config["phone_number_id"]),
            str(row.config["team_number"]),
            message,
            whatsapp.SAMPLE,
        )
    except ConnectorError as e:
        raise _refused(e) from e


# ---- Google (Sheets and Calendar): OAuth ----


async def _google_client(
    session: SessionDep, settings: SettingsDep, org_id: uuid.UUID, kind: str
) -> google_sheets.Client | None:
    """The client this business saved: for this app first, else for its other Google app."""
    for k in sorted(GOOGLE_KINDS, key=lambda x: x != kind):
        row = await _row(session, org_id, k)
        if row is not None and row.credentials_encrypted:
            return google_sheets.Tokens.load(decrypt(settings, row.credentials_encrypted)).client
    return None


async def _client_from(
    body: GoogleConnect, session: SessionDep, settings: SettingsDep, org_id: uuid.UUID, kind: str
) -> google_sheets.Client:
    client_id, secret = body.client_id.strip(), body.client_secret.get_secret_value().strip()
    if not client_id and not secret:
        saved = await _google_client(session, settings, org_id, kind)
        if saved is None:
            raise AppError("google_client_required", "Paste your Google client ID and secret.", 422)
        return saved
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", client_id):
        raise AppError(
            "invalid_client_id",
            "Copy the client ID again. It ends with .apps.googleusercontent.com",
            422,
        )
    if not re.fullmatch(r"[!-~]+", secret):
        raise AppError("invalid_client_secret", "Copy the client secret again.", 422)
    return google_sheets.Client(client_id, secret)


@router.post("/integrations/{slug}/connect", response_model=ConnectOut)
async def connect_google(
    slug: Literal["google-sheets", "google-calendar"],
    body: GoogleConnect,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    request: Request,
) -> ConnectOut:
    _need_confirmed_email(ctx)
    kind = slug.replace("-", "_")
    client = await _client_from(body, session, settings, ctx.organization_id, kind)
    state = secrets.token_urlsafe(32)
    verifier, challenge = google_sheets.pkce_pair()
    # Back to the web app they came from (old or new one), only if it is one of ours.
    origin = request.headers.get("origin", "")
    await redis.set(
        google_sheets.STATE_PREFIX + state,
        json.dumps(
            {
                "org": str(ctx.organization_id),
                "user": str(ctx.user.id),
                "verifier": verifier,
                "kind": kind,
                "client_id": client.id,
                "client_secret": encrypt(settings, client.secret),
                "web": origin if origin in settings.cors_origin_list else "",
            }
        ),
        ex=google_sheets.STATE_TTL_S,
    )
    scopes = google_sheets.SCOPES if kind == google_sheets.KIND else google_calendar.SCOPES
    return ConnectOut(
        authorize_url=google_sheets.authorize_url(settings, client.id, state, challenge, scopes)
    )


def _back(settings: SettingsDep, web: str = "", **params: str) -> RedirectResponse:
    return RedirectResponse(
        f"{web or settings.web_base_url}/integrations?{urlencode(params)}", status_code=303
    )


@router.get("/integrations/google-sheets/callback", include_in_schema=False)
async def google_callback(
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
    st = json.loads(raw)
    kind, web = st["kind"], st["web"]
    if error or not code:
        return _back(settings, web, error="denied")
    org_id, user_id = uuid.UUID(st["org"]), uuid.UUID(st["user"])
    await set_tenant(session, org_id=org_id, user_id=user_id)
    member = await session.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id, OrganizationMember.user_id == user_id
        )
    )
    if member is None or not Role(member.role).at_least(Role.ADMIN):
        return _back(settings, web, error="forbidden")
    calendar = kind == google_calendar.KIND
    try:
        tokens = await google_sheets.exchange_code(
            http,
            settings,
            google_sheets.Client(st["client_id"], decrypt(settings, st["client_secret"])),
            code,
            st["verifier"],
            datetime.now(UTC),
            need_scope=google_calendar.SCOPE if calendar else "",
        )
        if calendar:
            await google_calendar.check_api_on(http, tokens.access_token)
        email = await google_sheets.account_email(http, tokens.access_token)
        config: dict[str, Any] = (
            {}
            if calendar
            else dict(await google_sheets.create_spreadsheet(http, tokens.access_token))
        )
    except Exception as e:
        log.warning("google connect failed", extra={"error_type": type(e).__name__, "app": kind})
        return _back(settings, web, error=getattr(e, "reason", "google"))
    await _save_connected(
        session, request, org_id=org_id, user_id=user_id, kind=kind, secret=tokens.dump(),
        events=google_calendar.EVENTS if calendar else google_sheets.DEFAULT_EVENTS,
        config=config, account=email, settings=settings,
    )  # fmt: skip
    return _back(settings, web, connected=kind)


# ---- change and disconnect ----


@router.patch("/integrations/{slug}", response_model=IntegrationOut)
async def update_integration(
    slug: Literal["google-sheets", "slack"],
    body: IntegrationPatch,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> IntegrationOut:
    kind = slug.replace("-", "_")
    row = await _connected(session, ctx.organization_id, kind)
    if body.events is not None:
        if kind == google_sheets.KIND and not set(body.events) <= SHEET_EVENTS:
            raise AppError("unsupported_event", "Google Sheets has no columns for that event.", 422)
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
    return _integration_out(settings, kind, row)


@router.delete("/integrations/{slug}", response_model=IntegrationOut)
async def disconnect_integration(
    slug: AppSlug,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    http: OutboundHttpDep,
    request: Request,
) -> IntegrationOut:
    kind = slug.replace("-", "_")
    row = await _row(session, ctx.organization_id, kind)
    if row is None:
        return _integration_out(settings, kind, None)
    if row.credentials_encrypted and kind in GOOGLE_KINDS:
        # Google ends the whole sign-in, so not while our other Google app uses the same account
        # and the same client.
        other_kind = next(k for k in GOOGLE_KINDS if k != kind)
        other = await _row(session, ctx.organization_id, other_kind)
        try:
            tokens = google_sheets.Tokens.load(decrypt(settings, row.credentials_encrypted))
            shared = False
            if other and other.credentials_encrypted and other.account_email == row.account_email:
                theirs = google_sheets.Tokens.load(decrypt(settings, other.credentials_encrypted))
                shared = theirs.client.id == tokens.client.id
            if not shared:
                await google_sheets.revoke(http, tokens.refresh_token)
        except Exception:
            log.warning("google token revoke failed")
    row.status = "disconnected"
    row.credentials_encrypted = None
    row.account_email = None
    row.last_error = None
    record(
        session, action=actions.INTEGRATION_DISCONNECTED, entity_type="integration",
        entity_id=row.id, organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        after={"kind": kind}, request=request,
    )  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return _integration_out(settings, kind, row)
