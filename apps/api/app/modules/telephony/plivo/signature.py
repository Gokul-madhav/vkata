"""Plivo webhook signature V3 (verified 2026-11-30, ADR 0002 #2).

Docs: https://plivo.com/docs/voice/concepts/signature-validation. Algorithm ported from the
official SDK (`plivo/utils/signature_v3.py`, github.com/plivo/plivo-python) so we don't pull the
synchronous SDK and its dependencies into the api:

- GET: the full URL with its query parameters sorted by name (`k=v` joined by `&`).
- POST: the URL (sorted query, then `.` if there is a query) followed by the POST params sorted
  by name, each name immediately followed by its value, no separators.
- Append `.` + nonce (`X-Plivo-Signature-V3-Nonce`), HMAC-SHA256 with the auth token, Base64.
- The header may carry several comma-separated signatures (rotated tokens); any match is valid.

Differences from the SDK: comparison is constant-time.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from collections.abc import Mapping, Sequence
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

Params = Mapping[str, str | Sequence[str]]


def _first(value: str | Sequence[str]) -> str:
    if isinstance(value, str):
        return value
    return value[0] if value else ""


def _sorted_query(params: Mapping[str, str | Sequence[str]]) -> str:
    # Plivo signs only the first value of a repeated query key.
    return "&".join(f"{k}={_first(params[k])}" for k in sorted(params))


def _sorted_post_params(params: Params) -> str:
    out = []
    for key in sorted(params):
        value = params[key]
        if isinstance(value, str):
            out.append(f"{key}{value}")
        else:
            out.append("".join(f"{key}{v}" for v in sorted(value)))
    return "".join(out)


def _base_url(uri: str, *, has_post_params: bool) -> str:
    parsed = urlparse(uri)
    base = urlunparse((parsed.scheme, parsed.netloc, unquote(parsed.path), "", "", ""))
    query = {k: v for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
    query_string = _sorted_query(query)
    if query_string or has_post_params:
        base += "?" + query_string
    if query_string and has_post_params:
        base += "."
    return base


def signed_string(method: str, uri: str, params: Params | None = None) -> str:
    params = params or {}
    if method.upper() == "GET":
        parsed = urlparse(uri)
        base = urlunparse((parsed.scheme, parsed.netloc, unquote(parsed.path), "", "", ""))
        merged: dict[str, str | Sequence[str]] = dict(params)
        merged.update(parse_qs(parsed.query, keep_blank_values=True))
        query_string = _sorted_query(merged)
        return base + ("?" + query_string if query_string else "")
    return _base_url(uri, has_post_params=bool(params)) + _sorted_post_params(params)


def compute_signature(auth_token: str, method: str, uri: str, nonce: str, params: Params) -> str:
    message = f"{signed_string(method, uri, params)}.{nonce}".encode()
    digest = hmac.new(auth_token.encode(), message, hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def validate_v3_signature(
    *,
    method: str,
    uri: str,
    nonce: str | None,
    signature_header: str | None,
    auth_token: str,
    params: Params | None = None,
) -> bool:
    if not nonce or not signature_header or not auth_token:
        return False
    expected = compute_signature(auth_token, method, uri, nonce, params or {})
    return any(
        hmac.compare_digest(expected.encode(), candidate.strip().encode())
        for candidate in signature_header.split(",")
    )
