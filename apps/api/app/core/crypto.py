"""Secrets at rest (Phase 9): webhook signing secrets and OAuth tokens are stored encrypted
with Fernet (AES-128-CBC + HMAC-SHA256). ENCRYPTION_KEYS may list several keys: the first
encrypts, any decrypts, so keys can be rotated. In development an empty setting derives a key
from JWT_SECRET (the settings validator refuses that in staging/production)."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.settings import ApiSettings

__all__ = ["InvalidToken", "decrypt", "encrypt"]


def _box(settings: ApiSettings) -> MultiFernet:
    raw = settings.encryption_keys.get_secret_value()
    keys = [k.strip() for k in raw.split(",") if k.strip()]
    if not keys:
        digest = hashlib.sha256(
            b"vkata-dev-encryption:" + settings.jwt_secret.get_secret_value().encode()
        ).digest()
        keys = [base64.urlsafe_b64encode(digest).decode()]
    return MultiFernet([Fernet(k) for k in keys])


def encrypt(settings: ApiSettings, plaintext: str) -> str:
    return _box(settings).encrypt(plaintext.encode()).decode()


def decrypt(settings: ApiSettings, token: str) -> str:
    return _box(settings).decrypt(token.encode()).decode()
