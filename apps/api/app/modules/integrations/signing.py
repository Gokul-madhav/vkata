"""Webhook signatures and URL safety (Phase 9).

Every webhook request carries:
    X-Vkata-Event:      call.completed
    X-Vkata-Event-Id:   the event id (the same on retries and replays: de-duplicate on it)
    X-Vkata-Delivery:   this delivery's id
    X-Vkata-Timestamp:  unix seconds when it was signed
    X-Vkata-Signature:  v1=<hex HMAC-SHA256(secret, f"{timestamp}.{raw body}")>

A receiver recomputes the HMAC over the raw body with its secret, compares in constant time,
and rejects timestamps older than 5 minutes (replay protection). See docs/integrations.md.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import re
import secrets
import socket
from urllib.parse import urlsplit, urlunsplit

SECRET_PREFIX = "whsec_"  # noqa: S105  (a prefix, not a secret)
TOLERANCE_S = 300


def new_secret() -> str:
    return SECRET_PREFIX + secrets.token_urlsafe(32)


def hint(secret: str) -> str:
    return "…" + secret[-4:]


def sign(secret: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return "v1=" + mac.hexdigest()


def verify(secret: str, timestamp: int, body: bytes, signature: str, now: int) -> bool:
    """What a receiver does (used by the tests and documented for customers)."""
    if abs(now - timestamp) > TOLERANCE_S:
        return False
    return hmac.compare_digest(sign(secret, timestamp, body), signature)


class UnsafeUrl(ValueError):
    pass


def check_url_shape(url: str, *, allow_private: bool) -> str:
    """Shape rules at save time: https (http only for local receivers), a host, no
    credentials in the URL."""
    try:
        parts = urlsplit(url.strip())
        _ = parts.port  # raises when it is not a number up to 65535
        (parts.hostname or "").encode("idna")  # raises on empty or too long parts
    except ValueError as e:
        raise UnsafeUrl("This web address is not valid. Check it for typing mistakes.") from e
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise UnsafeUrl("Use a full https:// URL.")
    if re.search(r"\s", parts.hostname) or "\n" in url.strip():
        raise UnsafeUrl("This web address is not valid. Check it for typing mistakes.")
    if parts.scheme == "http" and not allow_private:
        raise UnsafeUrl("Use https://. Plain http is allowed only for local testing.")
    if parts.username or parts.password:
        raise UnsafeUrl("Don't put a username or password in the URL.")
    if not allow_private:
        host = parts.hostname
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            raise UnsafeUrl("This address is not reachable from the internet.")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None  # a host name: checked again after DNS, when sending
        if ip is not None:
            _check_ip(ip)
    return url.strip()


def _check_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        not ip.is_global  # also carrier/VPC-internal ranges such as 100.64.0.0/10
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        raise UnsafeUrl("This address is private and can't receive webhooks.")


async def check_resolves_public(url: str, *, allow_private: bool) -> str | None:
    """At send time: every address the host resolves to must be public (no SSRF into the
    private network, including through DNS that changed after the URL was saved). Returns the
    checked address to connect to: looking the name up again could give another answer."""
    if allow_private:
        return None
    host = urlsplit(url).hostname or ""
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    for info in infos:
        _check_ip(ipaddress.ip_address(info[4][0]))
    addresses = [str(info[4][0]) for info in infos]
    return next((a for a in addresses if "." in a), addresses[0])  # IPv4 works everywhere


def pinned(url: str, address: str | None) -> tuple[str, dict[str, str], dict[str, str]]:
    """(URL, headers, httpx extensions) that send `url` to exactly `address`. The host name stays
    in the Host header and in the TLS certificate check."""
    if address is None:
        return url, {}, {}
    parts = urlsplit(url)
    ip = f"[{address}]" if ":" in address else address
    port = f":{parts.port}" if parts.port else ""
    host = parts.hostname or ""
    return (
        urlunsplit((parts.scheme, ip + port, parts.path, parts.query, "")),
        {"Host": host + port},
        {"sni_hostname": host},
    )
