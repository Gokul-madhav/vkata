"""Provider-facing endpoints: the Plivo Answer URL and callbacks (docs/telephony.md 3-4,
ADR 0002). Public (no user auth); every request must carry

1. our signed callback query (`o`, `c`, `s`): we minted this URL for this call; gives the tenant;
2. a valid Plivo V3 signature over the exact public URL and the POST params.

A request failing (1) is refused and only logged (it can't be attributed to a tenant). One
failing (2) is stored with `signature_valid=false` for inspection, refused with 403 and never
processed. Valid callbacks are stored once (dedupe on provider + event key), processing is
enqueued, and 200 is returned at once. The Answer URL is answered inline with XML.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request, Response

from app.api.deps import SessionDep, SettingsDep, TasksDep
from app.common.tasks import TaskQueue
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.calls.models import CallWebhookEvent
from app.modules.inbound import service as inbound
from app.modules.telephony.callbacks import CALLBACK_KINDS, verify_callback
from app.modules.telephony.plivo.events import parse
from app.modules.telephony.plivo.signature import validate_v3_signature
from app.modules.telephony.processing import (
    PROCESS_WEBHOOK,
    answer_call,
    record_webhook,
    transfer_xml,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/telephony", tags=["telephony"], include_in_schema=False)
XML = "application/xml"


def public_url(settings: ApiSettings, request: Request) -> str:
    """The URL Plivo called, as Plivo saw it. Behind a tunnel or load balancer the Host header
    is not that URL, so it is rebuilt from PUBLIC_API_URL."""
    url = settings.public_api_url.rstrip("/") + request.url.path
    return f"{url}?{request.url.query}" if request.url.query else url


async def _form(request: Request) -> tuple[dict[str, Any], dict[str, str]]:
    """(params for the signature: repeated keys as lists, flat payload to store)."""
    form = await request.form()
    multi: dict[str, list[str]] = {}
    for key, value in form.multi_items():
        if isinstance(value, str):
            multi.setdefault(key, []).append(value)
    params: dict[str, Any] = {k: v[0] if len(v) == 1 else v for k, v in multi.items()}
    flat = {k: v[0] for k, v in multi.items()}
    return params, flat


def _plivo_signed(settings: ApiSettings, request: Request, params: dict[str, Any]) -> bool:
    return validate_v3_signature(
        method="POST",
        uri=public_url(settings, request),
        nonce=request.headers.get("X-Plivo-Signature-V3-Nonce"),
        signature_header=request.headers.get("X-Plivo-Signature-V3"),
        auth_token=settings.plivo_auth_token.get_secret_value(),
        params=params,
    )


@router.post("/plivo/inbound/answer")
async def plivo_inbound_answer(
    request: Request, session: SessionDep, settings: SettingsDep, tasks: TasksDep
) -> Response:
    """Answer URL of the incoming-calls Application (modules/inbound). Only Plivo's V3
    signature can be checked here: the URL is fixed, not minted per call."""
    params, payload = await _form(request)
    if not _plivo_signed(settings, request, params):
        log.warning("incoming call with an invalid V3 signature")
        return Response(status_code=403)
    body, follow = await inbound.answer(session, settings, payload, provider="plivo")
    await session.commit()
    for f in follow:
        _enqueue_safely(tasks, f.task, *f.args)
    return Response(content=body, media_type=XML)


@router.post("/plivo/inbound/hangup")
async def plivo_inbound_hangup(
    request: Request, session: SessionDep, settings: SettingsDep, tasks: TasksDep
) -> Response:
    """Hangup URL of the incoming-calls Application: stored and processed like any hangup."""
    params, payload = await _form(request)
    if not _plivo_signed(settings, request, params):
        log.warning("incoming hangup with an invalid V3 signature")
        return Response(status_code=403)
    ids = await inbound.call_for_hangup(session, payload)
    if ids is None:
        return Response(status_code=200)  # refused before a call row was made
    org_id, call_id = ids
    event_id = await record_webhook(
        session,
        organization_id=org_id,
        call_id=call_id,
        provider="plivo",
        event=parse("hangup", payload),
        payload=payload,
        signature_valid=True,
    )
    await session.commit()
    if event_id is not None:
        _enqueue_safely(tasks, PROCESS_WEBHOOK, str(org_id), str(event_id))
    return Response(status_code=200)


@router.post("/plivo/{kind}")
async def plivo_callback(  # noqa: PLR0911  (one early return per refusal)
    kind: str,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    tasks: TasksDep,
) -> Response:
    if kind not in CALLBACK_KINDS:
        return Response(status_code=404)
    q = request.query_params
    ids = verify_callback(settings, q.get("o"), q.get("c"), q.get("s"))
    if ids is None:
        log.warning("plivo callback without a valid callback signature", extra={"kind": kind})
        return Response(status_code=403)
    org_id, call_id = ids
    params, payload = await _form(request)
    valid = validate_v3_signature(
        method="POST",
        uri=public_url(settings, request),
        nonce=request.headers.get("X-Plivo-Signature-V3-Nonce"),
        signature_header=request.headers.get("X-Plivo-Signature-V3"),
        auth_token=settings.plivo_auth_token.get_secret_value(),
        params=params,
    )
    await set_tenant(session, org_id=org_id)
    if kind == "transfer":
        # XML for a transfer we asked for (ADR 0008): not a status callback, nothing stored.
        if not valid:
            log.warning("plivo transfer fetch with an invalid V3 signature")
            return Response(status_code=403)
        return Response(content=await transfer_xml(session, settings, call_id), media_type=XML)
    event = parse(kind, payload)
    event_id = await record_webhook(
        session,
        organization_id=org_id,
        call_id=call_id,
        provider="plivo",
        event=event,
        payload=payload,
        signature_valid=valid,
    )
    if not valid:
        await session.commit()
        log.warning("plivo callback with an invalid V3 signature", extra={"kind": kind})
        return Response(status_code=403)

    if kind == "answer":
        body, follow = await answer_call(
            session, settings, provider="plivo", call_id=call_id, event=event
        )
        if event_id is not None:
            row = await session.get(CallWebhookEvent, event_id)
            if row is not None:  # applied inline; the worker has nothing left to do
                row.processed_at, row.attempts = datetime.now(UTC), 1
        await session.commit()
        for f in follow:
            # The caller is on the line waiting for this XML: a broker problem must not
            # turn it into an error (Plivo would hang up). Recording is optional.
            _enqueue_safely(tasks, f.task, *f.args)
        return Response(content=body, media_type=XML)

    await session.commit()
    if event_id is not None:
        # The row is stored: if the broker is down, the repair pass (telephony.repair) or a
        # provider retry processes it later, so Plivo still gets 200.
        _enqueue_safely(tasks, PROCESS_WEBHOOK, str(org_id), str(event_id))
    return Response(status_code=200)


def _enqueue_safely(tasks: TaskQueue, name: str, *args: str) -> None:
    try:
        tasks.enqueue(name, *args)
    except Exception:
        log.exception("could not enqueue a telephony task", extra={"task": name})
