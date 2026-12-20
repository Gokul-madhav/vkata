"""Buying credits with Razorpay: order, signature-checked verify and webhook, idempotent."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from app.core.settings import ApiSettings
from app.modules.billing import razorpay
from app.modules.members.roles import Role
from app.tests.conftest import Factory
from app.tests.phase4 import API, as_role, ready_org

SECRET, HOOK = "test_secret", "hook_secret"


@pytest.fixture
def paid_settings(app: FastAPI, settings: ApiSettings) -> ApiSettings:
    on = settings.model_copy(
        update={
            "razorpay_key_id": "rzp_test_123",
            "razorpay_key_secret": SecretStr(SECRET),
            "razorpay_webhook_secret": SecretStr(HOOK),
        }
    )
    app.state.settings = on
    return on


def _sig(secret: str, msg: bytes) -> str:
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


async def test_payments_off_without_keys(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    r = await client.get(f"{API}/billing/credits/packs", headers=org.h)
    assert r.status_code == 200 and r.json()["enabled"] is False and r.json()["key_id"] == ""
    assert [p["code"] for p in r.json()["packs"]] == ["starter", "growth", "scale"]
    r = await client.post(f"{API}/billing/credits/order", json={"pack": "starter"}, headers=org.h)
    assert r.status_code == 409


async def test_buy_credits_verify_and_webhook(
    client: httpx.AsyncClient,
    factory: Factory,
    paid_settings: ApiSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orders = iter(["order_A1", "order_B2"])

    async def fake_order(
        settings: ApiSettings, pack: razorpay.Pack, receipt: str, notes: dict[str, str]
    ) -> str:
        assert pack.paise == pack.rupees * 100 and receipt.startswith("cr_")
        return next(orders)

    monkeypatch.setattr(razorpay, "create_order", fake_order)
    org = await ready_org(client, factory)
    limit0 = (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["limit"]

    r = await client.post(f"{API}/billing/credits/order", json={"pack": "starter"}, headers=org.h)
    assert r.status_code == 200, r.text
    assert r.json() | {} == {
        "order_id": "order_A1",
        "key_id": "rzp_test_123",
        "amount_paise": 49900,
        "currency": "INR",
        "credits": 100,
        "name": "100 Vakta credits",
    }
    # A forged signature is refused; nothing is added.
    bad = {
        "razorpay_order_id": "order_A1",
        "razorpay_payment_id": "pay_X",
        "razorpay_signature": "0" * 64,
    }
    assert (
        await client.post(f"{API}/billing/credits/verify", json=bad, headers=org.h)
    ).status_code == 400
    good = dict(bad, razorpay_signature=_sig(SECRET, b"order_A1|pay_X"))
    r = await client.post(f"{API}/billing/credits/verify", json=good, headers=org.h)
    assert r.status_code == 200 and r.json().items() >= {"status": "paid", "credits": 100}.items()
    # Twice: still counted once.
    assert (
        await client.post(f"{API}/billing/credits/verify", json=good, headers=org.h)
    ).status_code == 200
    limit1 = (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["limit"]
    assert limit1 == limit0 + 100

    # Second order paid only through the webhook (browser closed).
    r = await client.post(f"{API}/billing/credits/order", json={"pack": "growth"}, headers=org.h)
    event = {
        "event": "order.paid",
        "payload": {
            "order": {"entity": {"id": "order_B2", "amount": 229900, "amount_paid": 229900}},
            "payment": {"entity": {"id": "pay_Y", "order_id": "order_B2", "amount": 229900}},
        },
    }
    raw = json.dumps(event).encode()
    url = f"{API}/billing/razorpay/webhook"
    assert (
        await client.post(url, content=raw, headers={"x-razorpay-signature": "nope"})
    ).status_code == 400
    for _ in range(2):
        r = await client.post(url, content=raw, headers={"x-razorpay-signature": _sig(HOOK, raw)})
        assert r.status_code == 200
    limit2 = (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["limit"]
    assert limit2 == limit1 + 500

    # The payment history: newest first, with who bought it (nobody for a free grant).
    r = await client.get(f"{API}/billing/payments", headers=org.h)
    assert r.json()["total"] == 2
    newest, oldest = r.json()["items"]
    assert newest["payment_id"] == "pay_Y" and newest["amount_paise"] == 229900
    assert oldest["credits"] == 100 and oldest["status"] == "paid" and oldest["bought_by"]
    assert oldest["free"] is False
    manager = await as_role(factory, org, Role.MANAGER)
    assert (await client.get(f"{API}/billing/payments", headers=manager)).status_code == 403
    d = (await client.get(f"{API}/billing/details", headers=manager)).json()
    assert d["bought_credits"] == 600 and d["plan_credits"] + 600 == limit2

    # Another org can't verify this org's order, or see its payments.
    other = await ready_org(client, factory)
    r = await client.get(f"{API}/billing/payments", headers=other.h)
    assert r.json()["items"] == []
    r = await client.post(f"{API}/billing/credits/verify", json=good, headers=other.h)
    assert r.status_code == 404
