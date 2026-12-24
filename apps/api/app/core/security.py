"""Passwords (Argon2id), JWTs (access + single-purpose action tokens) and opaque tokens.

- Access tokens: HS256 JWT, ~15 min, audience `vkata:access`. No org inside: the org comes from
  `X-Org-Id` and is checked against membership on every request.
- Action tokens (verify email, reset password): JWT with a purpose-specific audience and a
  fingerprint of the state they change, so each is single-use: verifying sets email_verified_at
  and resetting changes password_hash, which invalidates the fingerprint.
- Refresh and invitation tokens: random opaque strings; only their SHA-256 is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.errors import AppError
from app.core.settings import ApiSettings

# argon2-cffi defaults follow RFC 9106 (Argon2id). check_needs_rehash upgrades old hashes.
_hasher = PasswordHasher()
# Verified against when the email is unknown, so login timing does not reveal accounts.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

PASSWORD_MIN = 10
PASSWORD_MAX = 128
# Short blocklist of the most common passwords that pass the length rule.
_COMMON = frozenset(
    {
        "password12", "password123", "password1234", "1234567890", "12345678910",
        "qwertyuiop", "qwerty12345", "iloveyou123", "admin12345", "welcome123",
        "abc1234567", "letmein1234", "1q2w3e4r5t", "passw0rd123", "india12345",
    }
)  # fmt: skip


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str, email: str = "") -> list[str]:
    """NIST SP 800-63B style: length, not common, not the email. No composition rules."""
    problems = []
    if len(password) < PASSWORD_MIN:
        problems.append(f"Use at least {PASSWORD_MIN} characters.")
    if len(password) > PASSWORD_MAX:
        problems.append(f"Use at most {PASSWORD_MAX} characters.")
    lowered = password.lower()
    if lowered in _COMMON or len(set(password)) < 4:
        problems.append("This password is too common or too simple.")
    local = email.split("@", 1)[0].lower()
    if len(local) >= 4 and local in lowered:
        problems.append("Don't include your email address in the password.")
    return problems


def check_password(password: str, email: str = "") -> None:
    problems = password_problems(password, email)
    if problems:
        raise AppError("weak_password", "Password does not meet the policy", 422, problems)


# ---- opaque tokens ----


def new_token() -> tuple[str, str]:
    """Returns (token for the client, sha256 hex to store)."""
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- JWT ----

Purpose = Literal["access", "verify_email", "reset_password", "cancel_booking"]
_ALG = "HS256"


def _now() -> datetime:
    return datetime.now(UTC)


def _aud(purpose: Purpose) -> str:
    return f"vkata:{purpose}"


def fingerprint(settings: ApiSettings, value: str) -> str:
    key = settings.jwt_secret.get_secret_value().encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()[:32]


def encode_token(
    settings: ApiSettings,
    purpose: Purpose,
    user_id: uuid.UUID,
    ttl: timedelta,
    extra: dict[str, Any] | None = None,
) -> str:
    now = _now()
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "iss": settings.jwt_issuer,
        "aud": _aud(purpose),
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        "jti": uuid.uuid4().hex,
        **(extra or {}),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=_ALG)


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    issued_at: datetime
    raw: dict[str, Any]


def decode_token(settings: ApiSettings, purpose: Purpose, token: str) -> TokenClaims:
    """Raises AppError(401 for access, 400 otherwise) for any invalid, expired or wrong-purpose
    token. The reason is not revealed to the client."""
    status = 401 if purpose == "access" else 400
    code = "invalid_token" if purpose == "access" else "invalid_or_expired_link"
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[_ALG],
            audience=_aud(purpose),
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "iat", "aud", "iss"]},
            leeway=10,
        )
        user_id = uuid.UUID(str(claims["sub"]))
    except (jwt.PyJWTError, ValueError) as e:
        message = "Not authenticated" if purpose == "access" else "This link is invalid or expired"
        raise AppError(code, message, status) from e
    return TokenClaims(user_id, datetime.fromtimestamp(int(claims["iat"]), UTC), claims)


def access_token(settings: ApiSettings, user_id: uuid.UUID, session_version: int) -> str:
    return encode_token(
        settings,
        "access",
        user_id,
        timedelta(seconds=settings.access_token_ttl_s),
        {"sv": session_version},
    )
