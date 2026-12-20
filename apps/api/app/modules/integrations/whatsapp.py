"""WhatsApp connector: Meta's WhatsApp Cloud API, with the business's own WhatsApp account.

The admin pastes the phone number ID, the WhatsApp Business account ID and a system-user access
token, then switches on any of four messages and picks an approved template for each:

| Message       | Goes to      | When |
|---|---|---|
| `details`     | the caller   | during a call they ask for details to be sent |
| `appointment` | the caller   | the agent books a slot, or that booking is moved |
| `missed`      | the customer | a campaign or lead call is not answered (once per number in 24 h) |
| `team`        | own team     | a call ends with an interested lead |

WhatsApp allows only approved templates for messages a business sends first. Each {{n}} in the
template is filled with a field of the event or with fixed text. Customers on the do-not-call
list get nothing, and the admin must confirm that customers agreed to WhatsApp messages.
Meta's answer means "accepted"; whether the phone got it is not tracked.
"""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select

from app.modules.contacts.models import Suppression
from app.modules.conversations.models import FollowUpTask
from app.modules.integrations.connectors import (
    ConnectorError,
    Job,
    Skipped,
    already_sent,
    is_test_call,
    person_name,
    person_phone,
    send,
)
from app.modules.organizations.models import Organization

KIND = "whatsapp"
TITLE = "WhatsApp"
API = "https://graph.facebook.com/v27.0"
MAX_PAGES = 5
MAX_PARAM = 300
MAX_AGE = timedelta(hours=1)  # a late "we tried to call you" is worse than none

MESSAGE_EVENTS: dict[str, list[str]] = {
    "details": ["information.requested"],
    "appointment": ["appointment.booked", "appointment.updated"],
    "missed": ["call.missed"],
    "team": ["lead.interested"],
}
COMMON = ("customer_name", "business_name", "agent_name")
FIELDS: dict[str, tuple[str, ...]] = {
    "details": (*COMMON, "request"),
    "appointment": ("customer_name", "business_name", "when", "request"),
    "missed": (*COMMON, "our_number"),
    "team": (*COMMON, "customer_phone", "result", "summary"),
}
SAMPLE = {
    "customer_name": "Anita", "business_name": "Your business", "agent_name": "Priya",
    "request": "Price list", "when": "Saturday 20 December, 11:00 AM",
    "our_number": "+911600000000", "customer_phone": "+919800000000", "result": "interested",
    "summary": "Wants a visit this week.",
}  # fmt: skip
TEXT_PREFIX = "text:"

_RETRY = {1, 2, 4, 80007, 130429, 131000, 131016, 131056, 131057, 133004}
_ACCESS = {0, 10, 190, 200}
_REASONS = {
    131026: "This number can't get WhatsApp messages (it may not be on WhatsApp).",
    130403: "This person blocked your business on WhatsApp.",
    131050: "This person stopped marketing messages from your business.",
    131049: "WhatsApp held the message back: this person got too much marketing lately.",
    131048: "WhatsApp limited your number because of spam reports.",
    131042: "There is a problem with the payment method in your WhatsApp account.",
    131031: "Your WhatsApp account is locked.",
    368: "Your WhatsApp account is blocked for now because of a policy problem.",
    133010: "The phone number is not registered for the WhatsApp Cloud API.",
    132000: "The template's blanks changed. Choose the template again.",
    132001: "The template no longer exists in this language, or is not approved.",
    132012: "A value does not fit the template. Check the blanks.",
    132015: "WhatsApp paused this template because of low quality.",
    132016: "WhatsApp switched this template off because of low quality.",
}


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _check(r: httpx.Response) -> dict[str, Any]:
    try:
        body = r.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    if r.is_success:
        return body
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    code = error.get("code") if error else None
    if code in _ACCESS or (code is None and r.status_code == 401):
        raise ConnectorError(
            "Meta refused the access token or it lacks a permission. Connect WhatsApp again.",
            retryable=False,
            reconnect=True,
            status=r.status_code,
        )
    retryable = code in _RETRY or r.status_code == 429 or (r.status_code >= 500 and code is None)
    raise ConnectorError(
        _REASONS.get(code or -1, f"WhatsApp refused the request (code {code or r.status_code})."),
        retryable=retryable,
        status=r.status_code,
    )


async def phone_number(http: httpx.AsyncClient, token: str, phone_number_id: str) -> dict[str, str]:
    r = await send(
        http,
        "GET",
        f"{API}/{phone_number_id}",
        params={"fields": "display_phone_number,verified_name"},
        headers=_auth(token),
    )
    b = _check(r)
    if not b.get("display_phone_number"):
        raise ConnectorError("That is not a WhatsApp phone number ID.", retryable=False)
    return {
        "display_phone_number": str(b["display_phone_number"]),
        "verified_name": str(b.get("verified_name") or ""),
    }


def blanks(template: dict[str, Any]) -> int | None:  # noqa: PLR0911
    """How many {{n}} the template's text has; None when we can't send it (a picture or file on
    top, named blanks, a button with a blank, one-time passwords)."""
    if template.get("category") == "AUTHENTICATION":
        return None
    count = 0
    for c in template.get("components") or []:
        kind, text = c.get("type"), str(c.get("text") or "")
        if kind == "BODY":
            found = re.findall(r"\{\{\s*([^}\s]+)\s*\}\}", text)
            if not all(f.isdigit() for f in found):
                return None
            count = len(set(found))
        elif kind == "HEADER":
            if c.get("format") != "TEXT" or "{{" in text:
                return None
        elif kind == "BUTTONS":
            for b in c.get("buttons") or []:
                if b.get("type") not in ("QUICK_REPLY", "URL", "PHONE_NUMBER"):
                    return None
                if "{{" in str(b.get("url") or ""):
                    return None
        elif kind != "FOOTER":
            return None
    return count


async def templates(http: httpx.AsyncClient, token: str, waba_id: str) -> list[dict[str, Any]]:
    """Approved templates we can send: name, language, text and number of blanks."""
    out: list[dict[str, Any]] = []
    params: dict[str, Any] = {"limit": 100}
    for _ in range(MAX_PAGES):
        r = await send(
            http, "GET", f"{API}/{waba_id}/message_templates", params=params, headers=_auth(token)
        )
        page = _check(r)
        for tpl in page.get("data") or []:
            n = blanks(tpl)
            if tpl.get("status") != "APPROVED" or n is None:
                continue
            body: dict[str, Any] = next(
                (c for c in tpl.get("components") or [] if c.get("type") == "BODY"), {}
            )
            out.append(
                {
                    "name": str(tpl["name"]),
                    "language": str(tpl["language"]),
                    "text": str(body.get("text") or ""),
                    "blanks": n,
                }
            )
        paging = page.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if not paging.get("next") or not after:
            break
        params = {"limit": 100, "after": after}
    return sorted(out, key=lambda x: (x["name"], x["language"]))


def _value(param: str, fields: dict[str, str]) -> str:
    raw = param.removeprefix(TEXT_PREFIX) if param.startswith(TEXT_PREFIX) else fields.get(param)
    # One line only: WhatsApp refuses line breaks and long gaps inside a blank.
    return " ".join((raw or "").split())[:MAX_PARAM] or "-"


async def send_template(  # noqa: PLR0917
    http: httpx.AsyncClient,
    token: str,
    phone_number_id: str,
    to: str,
    message: dict[str, Any],
    fields: dict[str, str],
) -> None:
    template: dict[str, Any] = {
        "name": message["template"],
        "language": {"code": message["language"]},
    }
    params = [{"type": "text", "text": _value(p, fields)} for p in message.get("params") or []]
    if params:
        template["components"] = [{"type": "body", "parameters": params}]
    r = await send(
        http,
        "POST",
        f"{API}/{phone_number_id}/messages",
        once=True,
        headers=_auth(token),
        json={
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "template",
            "template": template,
        },
    )
    _check(r)


def _message_for(job: Job) -> tuple[str, dict[str, Any]]:
    for name, events in MESSAGE_EVENTS.items():
        if job.event["type"] in events:
            message = (job.config.get("messages") or {}).get(name) or {}
            if not message.get("enabled"):
                break
            return name, message
    raise Skipped("This message is switched off.")


async def _recipient(job: Job, name: str) -> str:
    """Who gets it, or Skipped with the reason."""
    data, refs = job.data, job.delivery.payload or {}
    call_id = refs.get("call_id")
    if name == "team":
        if await already_sent(job, call_id=call_id):
            raise Skipped("Already sent for this call.")
        return str(job.config["team_number"])
    phone = person_phone(data)
    if data.get("erased") or not phone:
        raise Skipped("No phone number (the contact was erased).")
    if name == "appointment":
        if data["source"] != "voice_agent" or data["status"] != "booked":
            raise Skipped("Only for bookings made by the agent that are still on.")
        if job.event["type"] == "appointment.updated" and not refs.get("moved"):
            raise Skipped("The time did not change.")
    if name == "details" and await already_sent(job, call_id=call_id):
        raise Skipped("Already sent for this call.")
    if name == "missed":
        if await is_test_call(job.session, call_id):
            raise Skipped("A test call.")
        if await already_sent(job, phone=phone, hours=24):
            raise Skipped("This number got the message in the last 24 hours.")
    blocked = await job.session.scalar(
        select(Suppression.id).where(
            Suppression.organization_id == job.delivery.organization_id,
            Suppression.phone_e164 == phone,
        )
    )
    if blocked is not None:
        raise Skipped("The number is on your do-not-call list.")
    return phone


async def deliver(job: Job) -> None:
    name, message = _message_for(job)
    if job.now - job.delivery.created_at > MAX_AGE:
        raise ConnectorError("Too late to be useful, so it was not sent.", retryable=False)
    to = await _recipient(job, name)
    data = job.data
    org = await job.session.get(Organization, job.delivery.organization_id)
    analysis = data.get("analysis") or {}
    fields = {
        "customer_name": person_name(data) or "there",
        "business_name": org.name if org else "",
        "agent_name": str((data.get("agent") or {}).get("name") or ""),
        "request": str(data.get("details") or ""),
        "when": str(data.get("when") or ""),
        "our_number": str(data.get("from") or ""),
        "customer_phone": person_phone(data) or "",
        "result": str(analysis.get("outcome") or "").replace("_", " "),
        "summary": str(analysis.get("summary") or ""),
    }
    await send_template(
        job.http, job.secret(), str(job.config["phone_number_id"]), to, message, fields
    )
    if name == "details":  # the task stays open: they may have asked for something else
        task = await job.session.get(FollowUpTask, uuid.UUID(data["id"]))
        if task is not None:
            task.notes = f"{task.notes}\nDetails sent on WhatsApp.".strip()
