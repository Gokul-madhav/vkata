"""Google Sheets connector (Phase 9, the first integration).

Connect (admin): OAuth 2.0 authorization-code flow with PKCE and a single-use state kept in
Redis for 10 minutes. Scopes: `openid email` (to show which account is connected) and
`drive.file` (only files this app creates: we can't see the rest of the user's Drive). On
connect we create a spreadsheet "vkata calls" with a header row. Each subscribed event
(call.analyzed by default) appends one row with valueInputOption=RAW, so a value that starts
with "=" is stored as text and never runs as a formula.

The refresh token is stored encrypted (app/core/crypto.py) and never leaves the server.
Disconnect revokes it at Google and deletes it.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.crypto import decrypt, encrypt
from app.core.settings import ApiSettings
from app.modules.integrations.models import Integration

KIND = "google_sheets"
TITLE = "Google Sheets"
DEFAULT_EVENTS = ["call.analyzed"]
SCOPES = "openid email https://www.googleapis.com/auth/drive.file"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105  (a URL, not a password)
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SHEETS_URL = "https://sheets.googleapis.com/v4/spreadsheets"
STATE_PREFIX = "gsheets-oauth:v1:"
STATE_TTL_S = 600
SHEET_TITLE = "Calls"
HEADER = [
    "Event",
    "Call ended (UTC)",
    "Contact",
    "Phone",
    "Campaign",
    "Agent",
    "Call status",
    "Talk time (s)",
    "Outcome",
    "Buying intent",
    "Sentiment",
    "Satisfaction",
    "Next action",
    "Summary",
    "Follow-up",
    "Call ID",
]


class GoogleError(Exception):
    def __init__(self, message: str, *, retryable: bool = True, reconnect: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.reconnect = reconnect


def configured(settings: ApiSettings) -> bool:
    return bool(
        settings.google_oauth_client_id and settings.google_oauth_client_secret.get_secret_value()
    )


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    return verifier, challenge


def authorize_url(settings: ApiSettings, state: str, challenge: str) -> str:
    return (
        AUTH_URL
        + "?"
        + urlencode(
            {
                "client_id": settings.google_oauth_client_id,
                "redirect_uri": settings.google_oauth_redirect_url,
                "response_type": "code",
                "scope": SCOPES,
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
    )


def _raise_for(r: httpx.Response, what: str) -> None:
    if r.is_success:
        return
    error = ""
    with contextlib.suppress(ValueError):
        error = str(r.json().get("error", ""))
    if error == "invalid_grant" or r.status_code == 401:
        raise GoogleError(
            f"Google refused access ({what}). Reconnect Google Sheets.",
            retryable=False,
            reconnect=True,
        )
    raise GoogleError(
        f"Google {what} failed (HTTP {r.status_code}).",
        retryable=r.status_code >= 500 or r.status_code == 429,
    )


@dataclass
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: datetime

    def dump(self) -> str:
        return json.dumps(
            {
                "access_token": self.access_token,
                "refresh_token": self.refresh_token,
                "expires_at": self.expires_at.isoformat(),
            }
        )

    @classmethod
    def load(cls, raw: str) -> Tokens:
        d = json.loads(raw)
        return cls(d["access_token"], d["refresh_token"], datetime.fromisoformat(d["expires_at"]))


async def exchange_code(
    http: httpx.AsyncClient, settings: ApiSettings, code: str, verifier: str, now: datetime
) -> Tokens:
    r = await http.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret.get_secret_value(),
            "redirect_uri": settings.google_oauth_redirect_url,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
    )
    _raise_for(r, "sign-in")
    body = r.json()
    if not body.get("refresh_token"):
        raise GoogleError("Google sent no refresh token. Try connecting again.", retryable=False)
    return Tokens(
        body["access_token"],
        body["refresh_token"],
        now + timedelta(seconds=int(body.get("expires_in", 3600))),
    )


async def account_email(http: httpx.AsyncClient, access_token: str) -> str | None:
    r = await http.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
    if not r.is_success:
        return None
    email = r.json().get("email")
    return str(email) if email else None


async def create_spreadsheet(http: httpx.AsyncClient, access_token: str) -> dict[str, str]:
    auth = {"Authorization": f"Bearer {access_token}"}
    r = await http.post(
        SHEETS_URL,
        headers=auth,
        json={
            "properties": {"title": "vkata calls"},
            "sheets": [{"properties": {"title": SHEET_TITLE}}],
        },
    )
    _raise_for(r, "create spreadsheet")
    body = r.json()
    sheet = {"spreadsheet_id": body["spreadsheetId"], "spreadsheet_url": body["spreadsheetUrl"]}
    await append_rows(http, access_token, sheet["spreadsheet_id"], [HEADER])
    return sheet


async def append_rows(
    http: httpx.AsyncClient, access_token: str, spreadsheet_id: str, rows: list[list[Any]]
) -> None:
    r = await http.post(
        f"{SHEETS_URL}/{spreadsheet_id}/values/{SHEET_TITLE}!A1:append",
        params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
        headers={"Authorization": f"Bearer {access_token}"},
        json={"values": rows},
    )
    if r.status_code == 404:
        raise GoogleError(
            "The spreadsheet was deleted. Reconnect Google Sheets to create a new one.",
            retryable=False,
            reconnect=True,
        )
    _raise_for(r, "append row")


async def revoke(http: httpx.AsyncClient, token: str) -> None:
    with contextlib.suppress(httpx.HTTPError):  # disconnect still deletes our copy
        await http.post(REVOKE_URL, data={"token": token})


async def fresh_access_token(
    http: httpx.AsyncClient, settings: ApiSettings, integration: Integration, now: datetime
) -> str:
    """The stored access token, refreshed (and re-stored encrypted) when it is about to expire."""
    if not integration.credentials_encrypted:
        raise GoogleError("Google Sheets is not connected.", retryable=False, reconnect=True)
    tokens = Tokens.load(decrypt(settings, integration.credentials_encrypted))
    if tokens.expires_at - now > timedelta(seconds=60):
        return tokens.access_token
    r = await http.post(
        TOKEN_URL,
        data={
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret.get_secret_value(),
            "refresh_token": tokens.refresh_token,
            "grant_type": "refresh_token",
        },
    )
    _raise_for(r, "token refresh")
    body = r.json()
    tokens.access_token = body["access_token"]
    tokens.expires_at = now + timedelta(seconds=int(body.get("expires_in", 3600)))
    integration.credentials_encrypted = encrypt(settings, tokens.dump())
    return tokens.access_token


def _mask(phone: str | None) -> str:
    if not phone:
        return ""
    return phone[:3] + "*" * max(0, len(phone) - 7) + phone[-4:]


def row_for(event: dict[str, Any], *, include_phone: bool) -> list[Any]:
    """One sheet row from an event body (payloads.build)."""
    data = event.get("data") or {}
    if event["type"] == "followup.created":
        contact = data.get("contact") or {}
        phone = contact.get("phone")
        return [
            event["type"], "", contact.get("name") or "",
            (phone or "") if include_phone else _mask(phone), "", "", "", "", "", "", "", "", "",
            data.get("details") or "", data.get("kind") or "", data.get("call_id") or "",
        ]  # fmt: skip
    contact = data.get("contact") or {}
    phone = data.get("to") or contact.get("phone")
    analysis = data.get("analysis") or {}
    return [
        event["type"],
        (data.get("ended_at") or "")[:19].replace("T", " "),
        contact.get("name") or "",
        (phone or "") if include_phone else _mask(phone),
        (data.get("campaign") or {}).get("name") or ("Test call" if data.get("test_call") else ""),
        (data.get("agent") or {}).get("name") or "",
        data.get("status") or "",
        data.get("duration_s") if data.get("duration_s") is not None else "",
        analysis.get("outcome") or "",
        analysis.get("buying_intent") or "",
        analysis.get("sentiment") or "",
        analysis.get("satisfaction_score")
        if analysis.get("satisfaction_score") is not None
        else "",
        analysis.get("next_action") or "",
        analysis.get("summary") or "",
        "",
        data.get("id") or "",
    ]


async def deliver(
    http: httpx.AsyncClient,
    settings: ApiSettings,
    integration: Integration,
    event: dict[str, Any],
    now: datetime,
) -> None:
    token = await fresh_access_token(http, settings, integration, now)
    sheet_id = str((integration.config or {}).get("spreadsheet_id") or "")
    if not sheet_id:
        raise GoogleError("No spreadsheet yet. Reconnect Google Sheets.", retryable=False)
    include_phone = bool((integration.config or {}).get("include_phone", False))
    await append_rows(http, token, sheet_id, [row_for(event, include_phone=include_phone)])
