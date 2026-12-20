"""HubSpot connector: after an answered call is analysed, find the person in HubSpot by phone
number (or add them) and put the call result on their timeline as a note.

Access: a HubSpot "service key" the admin pastes (Development > Keys > Service keys), with
read and write scopes for contacts and notes. Existing contacts are never changed.
API version 2026-09 (HubSpot's dated versions).
"""

from __future__ import annotations

import html
import re
from typing import Any

import httpx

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

KIND = "hubspot"
TITLE = "HubSpot"
EVENTS = ["call.analyzed"]
API = "https://api.hubapi.com/crm/objects/2026-09"
NOTE_TO_CONTACT = 202


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _check(r: httpx.Response, what: str) -> dict[str, Any]:
    if r.is_success:
        body: dict[str, Any] = r.json()
        return body
    if r.status_code == 401:
        raise ConnectorError(
            "HubSpot refused the key. Connect HubSpot again with a new one.",
            retryable=False,
            reconnect=True,
            status=401,
        )
    if r.status_code == 403:
        raise ConnectorError(
            "The HubSpot key may not read and write contacts and notes. Add those scopes.",
            retryable=False,
            reconnect=True,
            status=403,
        )
    raise ConnectorError(
        f"HubSpot {what} failed (HTTP {r.status_code}).",
        retryable=r.status_code in (423, 429, 477) or r.status_code >= 500,
        status=r.status_code,
    )


async def verify(http: httpx.AsyncClient, token: str) -> None:
    for what in ("contacts", "notes"):
        r = await send(http, "GET", f"{API}/{what}", params={"limit": 1}, headers=_auth(token))
        _check(r, f"read {what}")


def _last10(phone: Any) -> str:
    return re.sub(r"\D", "", str(phone or ""))[-10:]


async def find_contact(http: httpx.AsyncClient, token: str, phone: str) -> str | None:
    """By the exact number first, then by HubSpot's text search, where the number may be written
    with spaces or without +91. A text hit counts only when its last 10 digits are the same."""
    exact = {
        "filterGroups": [
            {"filters": [{"propertyName": p, "operator": "EQ", "value": phone}]}
            for p in ("phone", "mobilephone")
        ]
    }
    for search in (exact, {"query": _last10(phone)}):
        r = await send(
            http,
            "POST",
            f"{API}/contacts/search",
            headers=_auth(token),
            json={**search, "properties": ["phone", "mobilephone"], "limit": 10},
        )
        for c in _check(r, "contact search").get("results") or []:
            props = c.get("properties") or {}
            if _last10(phone) in (_last10(props.get("phone")), _last10(props.get("mobilephone"))):
                return str(c["id"])
    return None


def note_for(data: dict[str, Any]) -> str:
    """HubSpot shows notes as HTML, so everything from the call is escaped."""
    a = data.get("analysis") or {}
    rows = [
        ("Agent", (data.get("agent") or {}).get("name")),
        ("Campaign", (data.get("campaign") or {}).get("name")),
        ("Result", a.get("outcome")),
        ("Buying intent", a.get("buying_intent")),
        ("Next step", a.get("next_action")),
        ("Talk time", f"{data['duration_s']} s" if data.get("duration_s") else None),
    ]
    lines = ["<b>Vakta call</b>", html.escape(str(a.get("summary") or ""))]
    lines += [f"{k}: {html.escape(str(v).replace('_', ' '))}" for k, v in rows if v]
    return "<br>".join(x for x in lines if x)[:60_000]


async def deliver(job: Job) -> None:
    data = job.data
    phone = person_phone(data)
    if not phone:
        raise Skipped("No phone number (the contact was erased).")
    if not data.get("answered_at"):
        raise Skipped("The call was not answered.")
    if await is_test_call(job.session, data["id"]):
        raise Skipped("A test call.")
    if await already_sent(job, call_id=data["id"]):
        raise Skipped("This call already has a note in HubSpot.")
    token = job.secret()
    contact_id = await find_contact(job.http, token, phone)
    if contact_id is None:
        r = await send(
            job.http,
            "POST",
            f"{API}/contacts",
            once=True,
            headers=_auth(token),
            json={"properties": {"firstname": person_name(data) or phone, "phone": phone}},
        )
        contact_id = str(_check(r, "add contact")["id"])
    r = await send(
        job.http,
        "POST",
        f"{API}/notes",
        once=True,
        headers=_auth(token),
        json={
            "properties": {
                "hs_timestamp": data.get("ended_at") or job.now.isoformat(),
                "hs_note_body": note_for(data),
            },
            "associations": [
                {
                    "to": {"id": contact_id},
                    "types": [
                        {
                            "associationCategory": "HUBSPOT_DEFINED",
                            "associationTypeId": NOTE_TO_CONTACT,
                        }
                    ],
                }
            ],
        },
    )
    _check(r, "add note")
