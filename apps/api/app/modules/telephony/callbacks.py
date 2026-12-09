"""Our own signatures on provider-facing URLs (ADR 0002 #3, #4).

1. **Callback URLs** carry `o` (org), `c` (call) and `s`, an HMAC over both. Plivo's V3
   signature proves the request came from Plivo; ours proves *we* minted the URL for that call,
   and gives the tenant before any database read (RLS needs it).
2. **Voice session token** for the `<Stream>` extraHeaders: Plivo allows only [A-Za-z0-9] there
   (verified 2026-11-30), so no JWT: org hex + call hex + expiry + HMAC hex, 138 characters.

Keys are derived from INTERNAL_SERVICE_SECRET with distinct labels, so neither token can be
used as the other or as a service JWT.
"""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from dataclasses import dataclass
from urllib.parse import urlencode

from app.core.settings import ApiSettings

CALLBACK_LABEL = b"vkata:telephony-callback:v1"
SESSION_LABEL = b"vkata:voice-session:v1"
CALLBACK_KINDS = ("answer", "ring", "hangup", "recording", "stream", "transfer")


def _key(settings: ApiSettings, label: bytes) -> bytes:
    secret = settings.internal_service_secret.get_secret_value().encode()
    return hmac.new(secret, label, hashlib.sha256).digest()


def _sig(key: bytes, message: str, length: int) -> str:
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()[:length]


# ---------- callback URLs ----------


def callback_query(settings: ApiSettings, org_id: uuid.UUID, call_id: uuid.UUID) -> str:
    sig = _sig(_key(settings, CALLBACK_LABEL), f"{org_id.hex}.{call_id.hex}", 32)
    return urlencode({"o": org_id.hex, "c": call_id.hex, "s": sig})


def callback_url(
    settings: ApiSettings, provider: str, kind: str, org_id: uuid.UUID, call_id: uuid.UUID
) -> str:
    if kind not in CALLBACK_KINDS:
        raise ValueError(f"unknown callback kind {kind!r}")
    base = settings.public_api_url.rstrip("/")
    return f"{base}/api/v1/telephony/{provider}/{kind}?{callback_query(settings, org_id, call_id)}"


def verify_callback(
    settings: ApiSettings, o: str | None, c: str | None, s: str | None
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """(org, call) if the query was minted by us, else None."""
    if not o or not c or not s:
        return None
    try:
        org_id, call_id = uuid.UUID(hex=o), uuid.UUID(hex=c)
    except ValueError:
        return None
    expected = _sig(_key(settings, CALLBACK_LABEL), f"{org_id.hex}.{call_id.hex}", 32)
    if not hmac.compare_digest(expected, s):
        return None
    return org_id, call_id


# ---------- voice session token ----------


@dataclass(frozen=True)
class VoiceSession:
    organization_id: uuid.UUID
    call_id: uuid.UUID
    expires_at: int


def session_token(
    settings: ApiSettings, org_id: uuid.UUID, call_id: uuid.UUID, *, now: float | None = None
) -> str:
    exp = int(now if now is not None else time.time()) + settings.voice_session_ttl_s
    body = f"{org_id.hex}{call_id.hex}{exp:010d}"
    return body + _sig(_key(settings, SESSION_LABEL), body, 64)


def verify_session_token(
    settings: ApiSettings, token: str, *, now: float | None = None
) -> VoiceSession | None:
    if len(token) != 138 or not token.isalnum():
        return None
    body, sig = token[:74], token[74:]
    if not hmac.compare_digest(_sig(_key(settings, SESSION_LABEL), body, 64), sig):
        return None
    exp = int(body[64:])
    if exp < int(now if now is not None else time.time()):
        return None
    return VoiceSession(
        organization_id=uuid.UUID(hex=body[:32]), call_id=uuid.UUID(hex=body[32:64]), expires_at=exp
    )
