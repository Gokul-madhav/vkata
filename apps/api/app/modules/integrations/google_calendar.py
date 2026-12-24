"""Google Calendar connector: bookings in the Vakta calendar are copied to the main Google
calendar of the connected account. One way only: events made in Google do not block slots here.

Same way to connect and the same callback URL as Google Sheets. Scope
`calendar.events.owned` (events on calendars the person owns). Each booking has a fixed Google
event id, so retries and moves change the same event and never make a second one.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.modules.integrations import google_sheets
from app.modules.integrations.connectors import Job, Skipped, send

KIND = "google_calendar"
TITLE = "Google Calendar"
EVENTS = ["appointment.booked", "appointment.updated"]
SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
SCOPES = f"openid email {SCOPE}"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GONE = (404, 410)


def event_id(appointment_id: str) -> str:
    """Google allows only a-v and 0-9 in an event id."""
    return "vakta" + appointment_id.replace("-", "").lower()


def body_for(data: dict[str, Any]) -> dict[str, Any]:
    lines = [
        f"Phone: {data['phone']}" if data.get("phone") else "",
        str(data.get("details") or ""),
        {
            "voice_agent": "Booked by the Vakta voice agent",
            "booking_page": "Booked by the customer on your booking page",
        }.get(str(data.get("source")), ""),
    ]
    return {
        "summary": data.get("name") or "Booking",
        "description": "\n".join(x for x in lines if x),
        "start": {"dateTime": data["starts_at"], "timeZone": data["timezone"]},
        "end": {"dateTime": data["ends_at"], "timeZone": data["timezone"]},
        "status": "confirmed",  # brings back an event deleted in Google
    }


async def check_api_on(http: httpx.AsyncClient, access_token: str) -> None:
    """Asked while connecting, so a switched-off API shows at once and not at the first booking."""
    r = await http.get(
        EVENTS_URL, params={"maxResults": 1}, headers={"Authorization": f"Bearer {access_token}"}
    )
    if r.status_code == 403:
        google_sheets.raise_for(r, "open calendar")


async def deliver(job: Job) -> None:
    data = job.data
    token = await google_sheets.fresh_access_token(job.http, job.settings, job.integration, job.now)
    kw: dict[str, Any] = {"headers": {"Authorization": f"Bearer {token}"}}
    eid = event_id(data["id"])
    url = f"{EVENTS_URL}/{eid}"
    if data["status"] == "cancelled" or data["erased"]:
        r = await send(job.http, "DELETE", url, **kw)
        if r.status_code in GONE:
            raise Skipped("It was not in Google Calendar.")
        google_sheets.raise_for(r, "delete event")
        return
    body = body_for(data)
    r = await send(job.http, "PATCH", url, json=body, **kw)
    if r.status_code in GONE:
        r = await send(job.http, "POST", EVENTS_URL, json={"id": eid, **body}, **kw)
        if r.status_code == 409:  # made by another delivery a moment ago
            r = await send(job.http, "PATCH", url, json=body, **kw)
    google_sheets.raise_for(r, "save event")
