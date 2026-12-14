"""Point incoming calls on our Plivo numbers at vkata.

Plivo sends an incoming call to the Answer URL of the *Application* linked to the dialled
number. vkata keeps one Application (PLIVO_INBOUND_APP_NAME) whose Answer/Hangup URLs are
`{PUBLIC_API_URL}/api/v1/telephony/plivo/inbound/answer|hangup`, and links each number that has
an answering agent to it.

Plivo REST (plivo.com/docs/voice/api/application, /api/number; from the docs, UNVERIFIED on a
live account):
- GET  /Account/{id}/Application/?limit=20&offset=N -> {"objects": [{"app_id", "app_name",...}]}
- POST /Account/{id}/Application/ {app_name, answer_url, answer_method, hangup_url,
  hangup_method} -> {"app_id"}
- POST /Account/{id}/Application/{app_id}/ {same fields}: update
- POST /Account/{id}/Number/{number}/ {"app_id"}: link a rented number (digits, no "+")

The public URL changes with every local tunnel, so the api re-syncs on start-up (main.py) and
each time an agent's numbers change.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.settings import ApiSettings

log = logging.getLogger(__name__)
ANSWER_PATH = "/api/v1/telephony/plivo/inbound/answer"
HANGUP_PATH = "/api/v1/telephony/plivo/inbound/hangup"


@dataclass
class SyncResult:
    ok: bool
    message: str
    linked: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)


def urls(settings: ApiSettings) -> tuple[str, str]:
    base = settings.public_api_url.rstrip("/")
    return base + ANSWER_PATH, base + HANGUP_PATH


async def sync(  # noqa: PLR0912  (one branch per Plivo answer)
    settings: ApiSettings, numbers: Iterable[str], client: httpx.AsyncClient | None = None
) -> SyncResult:
    """Create or update the Application, then link `numbers` (E.164) to it. Never raises:
    the result says what worked, for the agent page."""
    if settings.telephony_provider != "plivo":
        return SyncResult(True, "Test mode: no real phone line to connect.")
    if not settings.plivo_auth_id or not settings.public_api_url.startswith("https://"):
        return SyncResult(False, "Plivo or PUBLIC_API_URL is not set up.")
    own = client is None
    http = client or httpx.AsyncClient(timeout=settings.plivo_timeout_s)
    base = f"{settings.plivo_api_base.rstrip('/')}/Account/{settings.plivo_auth_id}"
    auth = httpx.BasicAuth(settings.plivo_auth_id, settings.plivo_auth_token.get_secret_value())
    answer, hangup = urls(settings)
    body = {
        "app_name": settings.plivo_inbound_app_name,
        "answer_url": answer,
        "answer_method": "POST",
        "hangup_url": hangup,
        "hangup_method": "POST",
    }

    async def req(method: str, path: str, **kw: Any) -> httpx.Response:
        return await http.request(method, base + path, auth=auth, **kw)

    try:
        app_id = await _find_app(req, settings.plivo_inbound_app_name)
        if app_id is None:
            r = await req("POST", "/Application/", json=body)
            if r.status_code not in (200, 201, 202):
                return SyncResult(False, f"Plivo refused to create the app ({r.status_code}).")
            app_id = str(r.json().get("app_id") or "")
        else:
            r = await req("POST", f"/Application/{app_id}/", json=body)
            if r.status_code not in (200, 201, 202):
                return SyncResult(False, f"Plivo refused to update the app ({r.status_code}).")
        result = SyncResult(True, "Connected.")
        for e164 in numbers:
            r = await req("POST", f"/Number/{e164.lstrip('+')}/", json={"app_id": app_id})
            if r.status_code in (200, 201, 202):
                result.linked.append(e164)
            else:
                result.failed[e164] = (
                    "Not a number rented on this Plivo account."
                    if r.status_code == 404
                    else f"Plivo said {r.status_code}."
                )
        if result.failed:
            result.ok, result.message = False, "Some numbers could not be connected."
        return result
    except (httpx.HTTPError, ValueError) as e:
        log.warning("plivo inbound sync failed", extra={"error": type(e).__name__})
        return SyncResult(False, "Plivo could not be reached. Try again in a minute.")
    finally:
        if own:
            await http.aclose()


async def _find_app(req: Any, name: str) -> str | None:
    for offset in range(0, 200, 20):
        r = await req("GET", "/Application/", params={"limit": 20, "offset": offset})
        if r.status_code != 200:
            return None
        objects = r.json().get("objects") or []
        for o in objects:
            if o.get("app_name") == name:
                return str(o.get("app_id"))
        if len(objects) < 20:
            return None
    return None
