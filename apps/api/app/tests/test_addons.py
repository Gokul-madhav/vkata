"""The monthly "Incoming calls" add-on: bought with Razorpay for 30 days at a time, incoming
calls answered only while it is active, price and free days from Vakta admin."""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.modules.billing import razorpay
from app.tests.conftest import Factory
from app.tests.phase4 import API
from app.tests.test_inbound import ANSWER, answering_org, plivo, ring
from app.tests.test_telephony import papp, pclient, psettings  # noqa: F401

pytestmark = pytest.mark.usefixtures("clean")

SECRET = "addon_secret"
ADMIN_EMAIL = "ops@vakta.example"


@pytest.fixture
def addon_on(papp: FastAPI, psettings: ApiSettings, engine: AsyncEngine) -> ApiSettings:  # noqa: F811
    on = psettings.model_copy(
        update={
            "inbound_addon_required": True,
            "razorpay_key_id": "rzp_test_1",
            "razorpay_key_secret": SecretStr(SECRET),
        }
    )
    papp.state.settings = on
    return on


@pytest.fixture(autouse=True)
async def reset_price(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE addon_prices SET rupees = 999, days = 30"))


def _admin_on(app: FastAPI) -> None:
    """After the test business is set up (with an admin, businesses can't self-approve)."""
    app.state.settings = app.state.settings.model_copy(
        update={"platform_admin_emails": ADMIN_EMAIL}
    )


def _sig(order: str, payment: str) -> str:
    return hmac.new(SECRET.encode(), f"{order}|{payment}".encode(), hashlib.sha256).hexdigest()


async def test_incoming_calls_need_the_monthly_addon(
    pclient: httpx.AsyncClient,  # noqa: F811
    addon_on: ApiSettings,
    factory: Factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orders = iter(["order_ad1", "order_ad2"])

    async def fake_order(
        settings: ApiSettings, pack: razorpay.Pack, receipt: str, notes: dict[str, str]
    ) -> str:
        assert pack.paise == 99900 and receipt.startswith("ad_")
        return next(orders)

    monkeypatch.setattr(razorpay, "create_order", fake_order)
    org, number = await answering_org(pclient, factory)

    # Not bought: the caller hears "not taking calls", and the agent tab says why.
    r = await plivo(pclient, addon_on, ANSWER, ring(number))
    assert "not taking calls" in r.text and "<Stream" not in r.text
    state = (await pclient.get(f"{API}/agents/{org.agent_id}/inbound", headers=org.h)).json()
    assert state["addon_required"] is True and state["addon_active"] is False
    addons = (await pclient.get(f"{API}/billing/addons", headers=org.h)).json()
    assert (
        addons[0].items() >= {"code": "inbound", "rupees": 999, "days": 30, "active": False}.items()
    )

    limit0 = (await pclient.get(f"{API}/billing", headers=org.h)).json()["minutes"]["limit"]

    # Buy it: order, then the checkout signature.
    r = await pclient.post(f"{API}/billing/addons/order", json={"code": "inbound"}, headers=org.h)
    assert r.status_code == 200, r.text
    assert r.json()["amount_paise"] == 99900 and r.json()["credits"] == 0
    pay = {
        "razorpay_order_id": "order_ad1",
        "razorpay_payment_id": "pay_1",
        "razorpay_signature": _sig("order_ad1", "pay_1"),
    }
    r = await pclient.post(f"{API}/billing/credits/verify", json=pay, headers=org.h)
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "addon_inbound" and r.json()["credits"] == 0
    until = datetime.fromisoformat(r.json()["ends_at"])
    assert timedelta(days=29, hours=23) < until - datetime.now(UTC) <= timedelta(days=30)
    # Credits are not changed by an add-on.
    billing = (await pclient.get(f"{API}/billing", headers=org.h)).json()
    assert billing["minutes"]["limit"] == limit0  # no credits added

    r = await plivo(pclient, addon_on, ANSWER, ring(number))
    assert "<Stream" in r.text

    # Paying early adds 30 days after the current end.
    await pclient.post(f"{API}/billing/addons/order", json={"code": "inbound"}, headers=org.h)
    pay = {
        "razorpay_order_id": "order_ad2",
        "razorpay_payment_id": "pay_2",
        "razorpay_signature": _sig("order_ad2", "pay_2"),
    }
    r = await pclient.post(f"{API}/billing/credits/verify", json=pay, headers=org.h)
    assert datetime.fromisoformat(r.json()["ends_at"]) - until == timedelta(days=30)


async def test_addon_runs_out(
    pclient: httpx.AsyncClient,  # noqa: F811
    papp: FastAPI,  # noqa: F811
    addon_on: ApiSettings,
    factory: Factory,
    engine: AsyncEngine,
) -> None:
    org, number = await answering_org(pclient, factory)
    _admin_on(papp)
    admin = factory.headers(await factory.user(ADMIN_EMAIL))
    r = await pclient.post(
        f"{API}/admin/orgs/{org.id}/addons", json={"code": "inbound", "days": 7}, headers=admin
    )
    assert r.status_code == 200, r.text
    assert r.json()["inbound_until"] is not None
    r = await plivo(pclient, addon_on, ANSWER, ring(number))
    assert "<Stream" in r.text
    async with engine.begin() as conn:  # the week is over
        await conn.execute(
            text("UPDATE credit_purchases SET ends_at = now() - interval '1 minute'")
        )
    r = await plivo(pclient, addon_on, ANSWER, ring(number, caller="+919812345679"))
    assert "not taking calls" in r.text


async def test_admin_sets_the_addon_price(
    pclient: httpx.AsyncClient,  # noqa: F811
    papp: FastAPI,  # noqa: F811
    addon_on: ApiSettings,
    factory: Factory,
) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    _admin_on(papp)
    admin = factory.headers(await factory.user(ADMIN_EMAIL))
    r = await pclient.put(
        f"{API}/admin/addons/inbound", json={"rupees": 1499, "days": 30}, headers=admin
    )
    assert r.status_code == 200 and r.json()["rupees"] == 1499
    addons = (
        await pclient.get(f"{API}/billing/addons", headers=factory.headers(owner, org))
    ).json()
    assert addons[0]["rupees"] == 1499
    r = await pclient.put(
        f"{API}/admin/addons/inbound",
        json={"rupees": 1, "days": 30},
        headers=factory.headers(owner),
    )
    assert r.status_code == 404  # not a platform admin
    r = await pclient.post(
        f"{API}/billing/addons/order", json={"code": "nope"}, headers=factory.headers(owner, org)
    )
    assert r.status_code == 404
