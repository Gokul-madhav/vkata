"""Free plan and its credits, plans paid by the month, the agent limit, credit held by running
calls, AI helpers using credits, email by SMTP, and deleting old recordings."""

from __future__ import annotations

import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr, ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.email import EmailMessage, SmtpEmailSender
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.assistant.llm import AssistantTurn, FakeAssistant
from app.modules.billing import razorpay
from app.modules.billing import service as billing
from app.modules.calls.models import Call, Recording
from app.modules.telephony.base import ProviderError
from app.modules.telephony.fake import FakeProvider
from app.modules.telephony.retention import delete_old
from app.tests.conftest import Factory
from app.tests.phase4 import API, READY_AGENT, Org, ready_org
from app.tests.test_billing_integrations import add_call, set_plan
from app.tests.test_payments import SECRET, _sig, paid_settings  # noqa: F401  (fixture)
from app.tests.test_platform_admin import _admin, admin_on  # noqa: F401  (fixture)
from app.tests.test_test_credits import spent

pytestmark = pytest.mark.usefixtures("clean")


async def get_billing(client: httpx.AsyncClient, h: dict[str, str]) -> dict[str, Any]:
    r = await client.get(f"{API}/billing", headers=h)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


# ---------- free plan ----------


async def test_free_credits_come_once_per_user(client: httpx.AsyncClient, factory: Factory) -> None:
    user = await factory.user()
    seen = []
    for name in ("First", "Second"):
        r = await client.post(f"{API}/orgs", json={"name": name}, headers=factory.headers(user))
        assert r.status_code == 201, r.text
        b = await get_billing(client, factory.headers(user, uuid.UUID(r.json()["id"])))
        assert b["plan"]["name"] == "Free" and b["agents"]["limit"] == 1
        seen.append((b["minutes"]["limit"], b["blocked"]))
    assert seen == [(10, None), (0, "minutes_exhausted")]


async def test_free_credits_do_not_renew(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    await set_plan(engine, org.id, "trial")
    await add_call(engine, org, ended=datetime.now(UTC) - timedelta(minutes=1), billed=240)
    later = datetime.now(UTC)
    async with create_sessionmaker(engine)() as s:
        await set_tenant(s, org_id=org.id)
        assert (await billing.plan_state(s, org.id)).plan_credits == 10
        for months in (1, 2, 5):  # the 6 that are left stay, and no new ones come
            st = await billing.plan_state(s, org.id, later + timedelta(days=31 * months))
            assert st.plan_credits == 6
            assert await billing.credits_left(s, org.id, later + timedelta(days=31 * months)) == 6
        await s.rollback()
    await add_call(engine, org, ended=datetime.now(UTC) - timedelta(minutes=1), billed=360)
    async with create_sessionmaker(engine)() as s:
        await set_tenant(s, org_id=org.id)
        st = await billing.plan_state(s, org.id, later + timedelta(days=31))
        assert st.plan_credits == 0
        assert await billing.dial_block_reason(s, org.id, later + timedelta(days=31))


async def test_admin_sets_credits_left(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    admin_on: None,  # noqa: F811
) -> None:
    owner = await factory.user()
    org_id = await factory.org(owner, plan="trial")
    h = factory.headers(owner, org_id)
    r = await client.post(f"{API}/agents", json={"name": "Asha", "config": READY_AGENT}, headers=h)
    agent_id = r.json()["id"]
    r = await client.post(f"{API}/agents/{agent_id}/publish", json={}, headers=h)
    assert r.status_code in (200, 201), r.text
    org = Org(org_id, h, agent_id, "")
    await add_call(engine, org, ended=datetime.now(UTC) - timedelta(seconds=1), billed=90)
    url = f"{API}/admin/orgs/{org.id}/credits"
    r = await client.put(url, json={"credits_left": 5}, headers=org.h)
    assert r.status_code in (403, 404)
    admin = await _admin(factory)

    async def left(n: int) -> float:
        r = await client.put(url, json={"credits_left": n, "note": "fix"}, headers=admin)
        assert r.status_code == 200, r.text
        return float(r.json()["credits_limit"] - r.json()["credits_used"])

    async def next_month() -> int:
        async with create_sessionmaker(engine)() as s:
            await set_tenant(s, org_id=org.id)
            st = await billing.plan_state(s, org.id, datetime.now(UTC) + timedelta(days=31))
            await s.rollback()
            return st.plan_credits

    assert await left(100) == 100.5  # 8.5 before: whole credits are added
    assert await left(100) == 100.5  # saving the same number again changes nothing
    assert await next_month() == 9  # the free ones that are left
    assert await left(3) == 3.5
    assert await left(0) == -0.5
    assert (await get_billing(client, org.h))["blocked"] == "minutes_exhausted"
    assert await next_month() == 0  # taken away for good
    assert (await client.put(url, json={"credits_left": -1}, headers=admin)).status_code == 422
    pays = (await client.get(f"{API}/billing/payments", headers=org.h)).json()
    assert [p["credits"] for p in pays["items"]] == [-4, -97, 92]


async def test_agent_limit_of_one_business(
    client: httpx.AsyncClient,
    factory: Factory,
    admin_on: None,  # noqa: F811
) -> None:
    owner = await factory.user()
    org = await factory.org(owner, plan="trial")
    h = factory.headers(owner, org)
    body = {"name": "Sales", "config": {}}
    assert (await client.post(f"{API}/agents", json=body, headers=h)).status_code == 201
    r = await client.post(f"{API}/agents", json=body, headers=h)
    assert r.status_code == 402 and "allows 1 agent." in r.json()["error"]["message"]

    url = f"{API}/admin/orgs/{org}/agent-limit"
    assert (await client.put(url, json={"max_agents": 3}, headers=h)).status_code in (403, 404)
    admin = await _admin(factory)
    r = await client.put(url, json={"max_agents": 3}, headers=admin)
    assert r.status_code == 200, r.text
    assert (r.json()["agents"], r.json()["agents_limit"], r.json()["agents_limit_own"]) == (1, 3, 3)
    assert (await client.post(f"{API}/agents", json=body, headers=h)).status_code == 201
    assert (await get_billing(client, h))["agents"] == {"used": 2, "limit": 3}
    r = await client.put(url, json={"max_agents": None}, headers=admin)  # back to the plan's
    assert r.json()["agents_limit"] == 1
    assert (await client.post(f"{API}/agents", json=body, headers=h)).status_code == 402


# ---------- paying for a plan ----------


async def test_buy_a_plan_renew_it_and_fall_back(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    paid_settings: ApiSettings,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    amounts: list[int] = []

    async def fake_order(
        settings: ApiSettings, paise: int, receipt: str, notes: dict[str, str]
    ) -> str:
        amounts.append(paise)
        return f"order_p{len(amounts)}"

    async def pay(order: str) -> None:
        body = {
            "razorpay_order_id": order,
            "razorpay_payment_id": f"pay_{order}",
            "razorpay_signature": _sig(SECRET, f"{order}|pay_{order}".encode()),
        }
        for _ in range(2):  # twice: still one month
            r = await client.post(f"{API}/billing/credits/verify", json=body, headers=org.h)
            assert r.status_code == 200, r.text

    monkeypatch.setattr(razorpay, "create_order", fake_order)
    org = await ready_org(client, factory)
    await set_plan(engine, org.id, "trial")
    # 100 bought credits, 30 minutes used: 10 from the plan, 20 from the bought ones.
    await client.post(f"{API}/billing/credits/order", json={"pack": "starter"}, headers=org.h)
    await pay("order_p1")
    await add_call(engine, org, ended=datetime.now(UTC) - timedelta(minutes=1), billed=1800)

    # Nobody changes plan for free any more.
    r = await client.post(f"{API}/billing/plan", json={"code": "starter"}, headers=org.h)
    assert r.status_code >= 400
    url = f"{API}/billing/plan/order"
    assert (await client.post(url, json={"code": "trial"}, headers=org.h)).status_code == 422
    r = await client.post(url, json={"code": "starter"}, headers=org.h)
    assert r.status_code == 200, r.text
    b = await get_billing(client, org.h)
    assert b["plan"]["code"] == "trial" and b["paid_until"] is None  # not paid yet
    assert amounts[1] == int(Decimal(next(iter(await price(engine, "starter")))) * 100)
    await pay("order_p2")

    b = await get_billing(client, org.h)
    assert b["plan"]["code"] == "starter" and b["status"] == "active"
    assert b["minutes"] == {"used": 0.0, "limit": b["plan"]["minutes_per_month"] + 80}
    first_end = datetime.fromisoformat(b["paid_until"])
    assert timedelta(days=27) < first_end - datetime.now(UTC) < timedelta(days=32)

    await client.post(url, json={"code": "starter"}, headers=org.h)  # a month more
    await pay("order_p3")
    until = datetime.fromisoformat((await get_billing(client, org.h))["paid_until"])
    assert until - first_end > timedelta(days=27)

    async with create_sessionmaker(engine)() as s:  # not renewed: the free plan again
        await set_tenant(s, org_id=org.id)
        st = await billing.plan_state(s, org.id, until + timedelta(minutes=1))
        assert st.plan.code == "trial" and st.subscription is not None
        assert st.subscription.paid_until is None and st.plan_credits == 0  # used once already


async def price(engine: AsyncEngine, code: str) -> list[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT price_inr_month FROM plans WHERE code = :c"), {"c": code}
        )
        return [str(r[0]) for r in rows]


async def test_a_plan_given_by_vakta_is_not_sold_again(
    client: httpx.AsyncClient,
    factory: Factory,
    paid_settings: ApiSettings,  # noqa: F811
) -> None:
    org = await ready_org(client, factory)  # growth, no end
    r = await client.post(f"{API}/billing/plan/order", json={"code": "growth"}, headers=org.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_already_active"


# ---------- credit held by running calls ----------


async def test_running_calls_never_hold_more_than_is_left(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    await set_plan(engine, org.id, "trial")  # 10 credits
    ended = datetime.now(UTC) - timedelta(minutes=1)
    ids = [
        await add_call(engine, org, ended=ended, billed=0, status=status, to=f"+91980000001{n}")
        for n, status in enumerate(("initiating", "in_progress", "initiating"))
    ]
    async with create_sessionmaker(engine)() as s:
        await set_tenant(s, org_id=org.id)
        a, b, c = [(await s.execute(select(Call).where(Call.id == i))).scalar_one() for i in ids]
        assert await billing.reserve_call(s, a, 330)
        assert await billing.reserve_call(s, b, 330)
        assert (a.reserved_s, b.reserved_s) == (330, 270)  # 600 s in all
        assert billing.talk_limit_s(a, 300) == 300 and billing.talk_limit_s(b, 300) == 260
        assert not await billing.reserve_call(s, c, 330)
        assert await billing.dial_block_reason(s, org.id) == "credits_held"
        a.status, a.billed_duration_s = "completed", 60  # a short call gives the rest back
        await s.flush()
        assert await billing.reserve_call(s, c, 330) and c.reserved_s == 270
        await s.commit()
    assert (await get_billing(client, org.h))["blocked"] is None  # passes by itself


# ---------- AI helpers ----------


async def test_assistant_uses_credits_and_stops_without_them(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    assistant: FakeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def turn(**_: Any) -> AssistantTurn:
        return AssistantTurn(
            [], "Hi", [], "end_turn", "claude-haiku-5-5", input_tokens=50_000, output_tokens=900
        )

    monkeypatch.setattr(assistant, "turn", turn)
    org = await ready_org(client, factory)
    body = {"messages": [{"role": "user", "content": "hello"}], "page": "/"}
    r = await client.post(f"{API}/assistant/chat", json=body, headers=org.h)
    assert r.status_code == 200, r.text
    rows = await spent(engine, org.id)
    assert [s for s, _ in rows] == ["assistant"] and rows[0][1] > 0

    await set_plan(engine, org.id, "trial")
    await add_call(engine, org, ended=datetime.now(UTC) - timedelta(minutes=1), billed=600)
    r = await client.post(f"{API}/assistant/chat", json=body, headers=org.h)
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_minutes_exhausted"


# ---------- email ----------


def test_smtp_sends_over_tls(settings: ApiSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    did: list[str] = []

    class Server:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            did.append(f"{host}:{port}")

        def __enter__(self) -> Server:
            return self

        def __exit__(self, *_: object) -> None: ...

        def starttls(self, context: object) -> None:
            did.append("tls")

        def login(self, user: str, password: str) -> None:
            did.append(f"login {user}")

        def send_message(self, m: Any) -> None:
            did.append(f"{m['To']}: {m['Subject']}")

    monkeypatch.setattr(smtplib, "SMTP", Server)
    on = settings.model_copy(
        update={"smtp_host": "mail.test", "smtp_user": "u", "smtp_password": SecretStr("p")}
    )
    SmtpEmailSender(on).deliver(EmailMessage("a@example.com", "Hello", "Text"))
    assert did == ["mail.test:587", "tls", "login u", "a@example.com: Hello"]


async def test_a_mail_failure_does_not_break_sign_up(
    settings: ApiSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(*_: object, **__: object) -> None:
        raise OSError("no route")

    monkeypatch.setattr(smtplib, "SMTP", down)
    await SmtpEmailSender(settings).send(EmailMessage("a@example.com", "Hello", "Text"))


def test_production_refuses_free_plan_switching() -> None:
    with pytest.raises(ValidationError, match="BILLING_SELF_SERVE_PLANS"):
        ApiSettings(_env_file=None, environment="production", billing_self_serve_plans=True)


# ---------- old recordings ----------


class Files:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    def delete(self, key: str) -> None:
        self.deleted.append(key)


async def _recording(engine: AsyncEngine, org: Org, name: str, days: float) -> uuid.UUID:
    at = datetime.now(UTC) - timedelta(days=days)
    call = await add_call(engine, org, ended=at, billed=60)
    async with create_sessionmaker(engine)() as s:
        rec = Recording(
            organization_id=org.id,
            call_id=call,
            provider="fake",
            provider_recording_id=name,
            s3_key=f"recordings/{name}",
            status="stored",
            created_at=at,
        )
        s.add(rec)
        await s.commit()
        return rec.id


async def test_recordings_go_after_fifteen_days(
    app: FastAPI,
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org = await ready_org(client, factory)
    old = await _recording(engine, org, "old", 15.1)
    stuck = await _recording(engine, org, "stuck", 20)
    new = await _recording(engine, org, "new", 14.9)
    files, provider = Files(), FakeProvider()
    really = provider.delete_recording

    async def delete(rec: str) -> None:
        if rec == "stuck":
            raise ProviderError("down", retryable=True)
        await really(rec)

    monkeypatch.setattr(provider, "delete_recording", delete)
    sm = create_sessionmaker(app_engine)  # as the app's own role: row security applies
    stats = await delete_old(sm, files, provider, datetime.now(UTC))  # type: ignore[arg-type]
    assert (stats.recordings, stats.failed) == (1, 1)
    assert files.deleted == ["recordings/old"] and provider.deleted_recordings == ["old"]
    async with create_sessionmaker(engine)() as s:
        rows = {r.id: (r.status, r.s3_key) for r in (await s.execute(select(Recording))).scalars()}
    assert rows == {
        old: ("deleted", None),
        stuck: ("stored", "recordings/stuck"),  # tried again next hour
        new: ("stored", "recordings/new"),
    }
    again = await delete_old(sm, files, FakeProvider(), datetime.now(UTC))  # type: ignore[arg-type]
    assert again.recordings == 1  # only the one that was stuck
