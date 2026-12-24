"""Buying credits with Razorpay: order, signature-checked verify and webhook, idempotent."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.settings import ApiSettings
from app.modules.audit.models import AuditLog
from app.modules.billing import razorpay
from app.modules.billing import service as billing_service
from app.modules.billing.models import CreditPurchase
from app.modules.members.roles import Role
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, as_role, ready_org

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
        settings: ApiSettings, paise: int, receipt: str, notes: dict[str, str]
    ) -> str:
        assert paise in (49900, 229900) and receipt.startswith("cr_")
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


async def _hook(client: httpx.AsyncClient, event: dict[str, Any]) -> None:
    raw = json.dumps(event).encode()
    r = await client.post(
        f"{API}/billing/razorpay/webhook",
        content=raw,
        headers={"x-razorpay-signature": _sig(HOOK, raw)},
    )
    assert r.status_code == 200, r.text


def _paid(order: str, pay: str, paise: int) -> dict[str, Any]:
    payment = {"id": pay, "order_id": order, "amount": paise}
    return {"event": "payment.captured", "payload": {"payment": {"entity": payment}}}


def _refund(
    order: str, pay: str, paise: int, total: int, name: str = "refund.processed"
) -> dict[str, Any]:
    refund = {"id": f"rfnd_{total}", "payment_id": pay, "amount": paise}
    payment = {"id": pay, "order_id": order, "amount": 49900, "amount_refunded": total}
    return {
        "event": name,
        "payload": {"refund": {"entity": refund}, "payment": {"entity": payment}},
    }


async def _pack(
    client: httpx.AsyncClient, org: Org, monkeypatch: pytest.MonkeyPatch, *, paid: bool = True
) -> tuple[str, str]:
    order, pay = f"order_{uuid.uuid4().hex[:12]}", f"pay_{uuid.uuid4().hex[:12]}"

    async def fake_order(*_: object, **__: object) -> str:
        return order

    monkeypatch.setattr(razorpay, "create_order", fake_order)
    r = await client.post(f"{API}/billing/credits/order", json={"pack": "starter"}, headers=org.h)
    assert r.status_code == 200, r.text
    if paid:
        await _hook(client, _paid(order, pay, 49900))
    return order, pay


async def _credits(client: httpx.AsyncClient, org: Org) -> tuple[int, int]:
    d = (await client.get(f"{API}/billing/details", headers=org.h)).json()
    return d["plan_credits"], d["bought_credits"]


async def _refund_audits(engine: AsyncEngine, org: Org) -> list[dict[str, Any]]:
    async with AsyncSession(engine) as s:
        rows = await s.scalars(
            select(AuditLog.after)
            .where(AuditLog.organization_id == org.id, AuditLog.action == "billing.refunded")
            .order_by(AuditLog.created_at)
        )
        return [a for a in rows if a]


async def test_a_full_refund_takes_back_unused_credits_once(
    client: httpx.AsyncClient,
    factory: Factory,
    paid_settings: ApiSettings,
    monkeypatch: pytest.MonkeyPatch,
    engine: AsyncEngine,
) -> None:
    org = await ready_org(client, factory)
    order, pay = await _pack(client, org, monkeypatch)
    plan, bought = await _credits(client, org)
    assert bought == 100
    async with AsyncSession(engine) as s:  # all of the plan's credits and 30 of the pack
        await billing_service.charge_credits(s, org.id, plan + 30, "test")
        await s.commit()

    # Only asked for, or for another payment of the same order: nothing yet.
    await _hook(client, _refund(order, pay, 49900, 49900, "refund.created"))
    await _hook(client, _refund(order, "pay_other", 49900, 49900))
    assert await _credits(client, org) == (plan, 100)
    for _ in range(3):  # Razorpay may send it again
        await _hook(client, _refund(order, pay, 49900, 49900))
    assert await _credits(client, org) == (plan, 30)  # the 70 unused ones are gone, once
    audits = await _refund_audits(engine, org)
    assert [(a["full"], a["credits_taken_back"]) for a in audits] == [(True, 70)]
    # The payment event coming late does not give them again.
    await _hook(client, _paid(order, pay, 49900))
    assert await _credits(client, org) == (plan, 30)
    taken, pack = (await client.get(f"{API}/billing/payments", headers=org.h)).json()["items"]
    assert pack["refunded"] is True and pack["status"] == "paid"
    assert (taken["pack"], taken["credits"], taken["refunded"]) == ("refund", -70, False)


async def test_partial_refunds_are_only_shown_to_the_platform_admin(
    client: httpx.AsyncClient,
    factory: Factory,
    app: FastAPI,
    paid_settings: ApiSettings,
    monkeypatch: pytest.MonkeyPatch,
    engine: AsyncEngine,
) -> None:
    org = await ready_org(client, factory)
    app.state.settings = paid_settings.model_copy(
        update={"platform_admin_emails": "boss@vakta.example"}
    )
    order, pay = await _pack(client, org, monkeypatch)
    before = await _credits(client, org)
    for _ in range(2):
        await _hook(client, _refund(order, pay, 10000, 10000))
    assert await _credits(client, org) == before
    assert [a["full"] for a in await _refund_audits(engine, org)] == [False]
    admin = factory.headers(await factory.user("boss@vakta.example"))
    url = f"{API}/admin/orgs/{org.id}"
    (shown,) = (await client.get(url, headers=admin)).json()["refunds"]
    assert shown.items() >= {
        "pack": "starter", "refunded_paise": 10000, "amount_paise": 49900,
        "credits_taken_back": 0, "payment_id": pay,
    }.items()  # fmt: skip
    # The rest is paid back too: now it is a full refund.
    await _hook(client, _refund(order, pay, 39900, 49900))
    assert await _credits(client, org) == (before[0], 0)
    (shown,) = (await client.get(url, headers=admin)).json()["refunds"]
    assert shown["credits_taken_back"] == 100 and shown["refunded_paise"] == 49900


async def test_refund_of_an_old_or_never_counted_pack_takes_nothing(
    client: httpx.AsyncClient,
    factory: Factory,
    paid_settings: ApiSettings,
    monkeypatch: pytest.MonkeyPatch,
    engine: AsyncEngine,
) -> None:
    org = await ready_org(client, factory)
    old, old_pay = await _pack(client, org, monkeypatch)
    async with engine.begin() as conn:  # bought two months ago: its credits ended with that month
        await conn.execute(
            update(CreditPurchase)
            .where(CreditPurchase.provider_order_id == old)
            .values(paid_at=CreditPurchase.paid_at - timedelta(days=62))
        )
    await _pack(client, org, monkeypatch)
    plan, bought = await _credits(client, org)
    assert bought == 100
    await _hook(client, _refund(old, old_pay, 49900, 49900))
    assert await _credits(client, org) == (plan, 100)  # the newer pack is not touched

    # The refund arrives before the payment event: the credits are never given.
    order, pay = await _pack(client, org, monkeypatch, paid=False)
    await _hook(client, _refund(order, pay, 49900, 49900))
    await _hook(client, _paid(order, pay, 49900))
    assert await _credits(client, org) == (plan, 100)
