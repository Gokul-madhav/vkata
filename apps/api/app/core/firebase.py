"""Firebase Authentication: check a Firebase ID token the browser got from Firebase.

No Firebase SDK: an ID token is an RS256 JWT signed by Google. We check it the way Firebase
documents (https://firebase.google.com/docs/auth/admin/verify-id-tokens#verify_id_tokens_using_a_third-party_jwt_library):
signature against Google's published keys, `aud` = our project id, `iss` =
https://securetoken.google.com/<project id>, not expired, issued and signed in in the past,
`sub` (the Firebase user id) not empty. Google's keys are cached for as long as Google says.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.x509 import load_pem_x509_certificate

from app.core.errors import AppError

CERTS_URL = (
    "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
)
LEEWAY_S = 60
_MAX_AGE = re.compile(r"max-age=(\d+)")

# Returns {key id: PEM certificate} and how many seconds it may be cached.
CertFetcher = Callable[[], Awaitable[tuple[dict[str, str], int]]]


@dataclass(frozen=True)
class FirebaseUser:
    uid: str
    email: str | None
    email_verified: bool
    phone: str | None
    name: str | None
    provider: str  # google.com, phone, password, emailLink ...


def _bad(message: str = "Sign-in expired or is not valid. Please sign in again.") -> AppError:
    return AppError("firebase_token_invalid", message, 401)


async def fetch_google_certs(client: httpx.AsyncClient | None = None) -> tuple[dict[str, str], int]:
    own = client is None
    http = client or httpx.AsyncClient(timeout=10)
    try:
        r = await http.get(CERTS_URL)
        r.raise_for_status()
        m = _MAX_AGE.search(r.headers.get("cache-control", ""))
        return dict(r.json()), int(m.group(1)) if m else 3600
    finally:
        if own:
            await http.aclose()


class FirebaseVerifier:
    def __init__(self, project_id: str, fetch: CertFetcher | None = None) -> None:
        self.project_id = project_id
        self._fetch = fetch or fetch_google_certs
        self._keys: dict[str, RSAPublicKey] = {}
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def _key(self, kid: str) -> RSAPublicKey:
        if kid in self._keys and time.monotonic() < self._expires:
            return self._keys[kid]
        async with self._lock:
            # Refresh when the cache is old, or once when a key is unknown (Google rotates).
            if kid not in self._keys or time.monotonic() >= self._expires:
                try:
                    certs, max_age = await self._fetch()
                except (httpx.HTTPError, ValueError) as e:
                    raise AppError(
                        "firebase_unavailable", "Sign-in is busy. Try again in a minute.", 503
                    ) from e
                keys: dict[str, RSAPublicKey] = {}
                for k, pem in certs.items():
                    public = load_pem_x509_certificate(pem.encode()).public_key()
                    if isinstance(public, RSAPublicKey):
                        keys[k] = public
                self._keys, self._expires = keys, time.monotonic() + max(60, max_age)
        if kid not in self._keys:
            raise _bad()
        return self._keys[kid]

    async def verify(self, token: str) -> FirebaseUser:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as e:
            raise _bad() from e
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(kid, str):
            raise _bad()
        key = await self._key(kid)
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self.project_id,
                issuer=f"https://securetoken.google.com/{self.project_id}",
                leeway=LEEWAY_S,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError as e:
            raise _bad() from e
        now = time.time()
        sub = claims.get("sub")
        auth_time = claims.get("auth_time")
        if not isinstance(sub, str) or not 0 < len(sub) <= 128:
            raise _bad()
        if not isinstance(auth_time, int | float) or auth_time > now + LEEWAY_S:
            raise _bad()
        if claims["iat"] > now + LEEWAY_S:
            raise _bad()
        firebase = claims.get("firebase") or {}
        email = claims.get("email")
        phone = claims.get("phone_number")
        name = claims.get("name")
        return FirebaseUser(
            uid=sub,
            email=email.strip().lower() if isinstance(email, str) and email else None,
            email_verified=claims.get("email_verified") is True,
            phone=phone if isinstance(phone, str) and phone else None,
            name=name.strip()[:120] if isinstance(name, str) and name.strip() else None,
            provider=str(firebase.get("sign_in_provider", "")),
        )
