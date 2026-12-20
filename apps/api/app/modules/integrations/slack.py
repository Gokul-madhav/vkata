"""Slack connector: posts to one channel through a Slack "incoming webhook" URL the admin pastes.
The URL is a secret (anyone with it can post), so it is stored encrypted and never shown again."""

from __future__ import annotations

from typing import Any

import httpx

from app.modules.integrations.connectors import (
    ConnectorError,
    Job,
    Skipped,
    already_sent,
    mask,
    person_name,
    person_phone,
    send,
)

KIND = "slack"
TITLE = "Slack"
DEFAULT_EVENTS = ["appointment.booked", "followup.created", "lead.interested"]
URL_PATTERN = r"^https://hooks\.slack\.com/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9]+$"
TITLES = {
    "lead.interested": "Interested lead",
    "followup.created": "New follow-up",
    "information.requested": "A caller asked for details",
    "appointment.booked": "New booking",
    "appointment.updated": "Booking changed",
    "call.missed": "Call not answered",
    "call.completed": "Call ended",
    "call.analyzed": "Call result",
}


def escape(s: Any) -> str:
    """Text from a call can't make links or mention people."""
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text_for(event: dict[str, Any], *, include_phone: bool, web_base_url: str) -> str:
    data = event.get("data") or {}
    analysis = data.get("analysis") or {}
    phone = person_phone(data)
    who = " · ".join(
        x for x in (person_name(data), (phone or "") if include_phone else mask(phone)) if x
    )
    kind = str(data.get("kind") or "").replace("_", " ") if "kind" in data else ""
    outcome = str(analysis.get("outcome") or "").replace("_", " ")
    lines = [
        f"*{TITLES.get(event['type'], event['type'])}*",
        escape(who),
        escape(f"When: {data['when']} ({data['status']})") if data.get("when") else "",
        escape(f"To do: {kind}") if kind else "",
        escape(data.get("details") or "")[:1000],
        escape(f"Result: {outcome}") if outcome else "",
        escape(analysis.get("summary") or "")[:1500],
    ]
    call_id = data.get("call_id") or (data.get("id") if event["type"].startswith("call.") else None)
    if event["type"] == "lead.interested":
        call_id = data.get("id")
    if call_id:
        lines.append(f"<{web_base_url}/calls/{call_id}|Open the call>")
    return "\n".join(x for x in lines if x)


async def post(http: httpx.AsyncClient, url: str, text: str) -> None:
    r = await send(http, "POST", url, once=True, json={"text": text})
    if r.is_success:
        return
    if r.status_code == 429 or r.status_code >= 500:
        raise ConnectorError(f"Slack is busy (HTTP {r.status_code}).", status=r.status_code)
    if r.status_code in (403, 404, 410):
        raise ConnectorError(
            "Slack refused: the webhook link or its channel was removed. Connect Slack again.",
            retryable=False,
            reconnect=True,
            status=r.status_code,
        )
    raise ConnectorError(
        f"Slack refused the message (HTTP {r.status_code}).", retryable=False, status=r.status_code
    )


async def deliver(job: Job) -> None:
    if job.data.get("erased"):
        raise Skipped("The contact was erased.")
    if job.event["type"] == "lead.interested" and await already_sent(
        job, call_id=str(job.data["id"])
    ):
        raise Skipped("Already posted for this call.")
    text = text_for(
        job.event,
        include_phone=bool(job.config.get("include_phone")),
        web_base_url=job.settings.web_base_url.rstrip("/"),
    )
    await post(job.http, job.secret(), text)
