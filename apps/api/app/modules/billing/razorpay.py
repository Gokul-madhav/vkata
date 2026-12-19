"""Razorpay for buying credits: create an order, check the checkout signature, check webhooks.

Flow (Razorpay "Standard Checkout"): the api creates an order (amount in paise) with the key id
and secret; the browser opens checkout.js with the order id; on success the browser sends back
razorpay_order_id / razorpay_payment_id / razorpay_signature, and the api checks
HMAC-SHA256(order_id + "|" + payment_id, key secret) using the order id it stored itself.
The `order.paid` / `payment.captured` webhook (X-Razorpay-Signature = HMAC-SHA256 of the raw
body with the webhook secret) marks the same purchase paid if the browser never came back.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.billing.models import CreditPack

API = "https://api.razorpay.com/v1"


@dataclass(frozen=True)
class Pack:
    code: str
    credits: int
    rupees: int

    @property
    def paise(self) -> int:
        return self.rupees * 100


async def packs(session: AsyncSession, settings: ApiSettings) -> list[Pack]:
    """The packs on sale: the ones the platform admin saved, else the CREDIT_PACKS setting."""
    rows = (
        (await session.execute(select(CreditPack).order_by(CreditPack.position, CreditPack.code)))
        .scalars()
        .all()
    )
    if rows:
        return [Pack(r.code, r.credits, r.rupees) for r in rows]
    return setting_packs(settings)


def setting_packs(settings: ApiSettings) -> list[Pack]:
    out = []
    for part in settings.credit_packs.split(","):
        bits = part.strip().split(":")
        if len(bits) == 3 and bits[1].isdigit() and bits[2].isdigit():
            out.append(Pack(bits[0][:20], int(bits[1]), int(bits[2])))
    return [p for p in out if p.credits > 0 and p.rupees > 0]


def enabled(settings: ApiSettings) -> bool:
    return bool(settings.razorpay_key_id and settings.razorpay_key_secret.get_secret_value())


def _hmac(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_payment(settings: ApiSettings, order_id: str, payment_id: str, signature: str) -> bool:
    secret = settings.razorpay_key_secret.get_secret_value()
    if not secret or not signature:
        return False
    expected = _hmac(secret, f"{order_id}|{payment_id}".encode())
    return hmac.compare_digest(expected, signature)


def verify_webhook(settings: ApiSettings, body: bytes, signature: str) -> bool:
    secret = settings.razorpay_webhook_secret.get_secret_value()
    if not secret or not signature:
        return False
    return hmac.compare_digest(_hmac(secret, body), signature)


async def create_order(
    settings: ApiSettings, pack: Pack, receipt: str, notes: dict[str, str]
) -> str:
    """The Razorpay order id for this pack."""
    auth = (settings.razorpay_key_id, settings.razorpay_key_secret.get_secret_value())
    body = {"amount": pack.paise, "currency": "INR", "receipt": receipt[:40], "notes": notes}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(f"{API}/orders", json=body, auth=auth)
    except httpx.HTTPError as e:
        raise AppError("payment_unavailable", "Couldn't reach Razorpay. Try again.", 502) from e
    if r.status_code == 401:
        raise AppError("payment_unavailable", "Razorpay rejected the API keys.", 502)
    if r.status_code >= 400:
        raise AppError("payment_unavailable", f"Razorpay returned HTTP {r.status_code}.", 502)
    order_id = str(r.json().get("id") or "")
    if not order_id.startswith("order_"):
        raise AppError("payment_unavailable", "Razorpay returned an unexpected answer.", 502)
    return order_id
