"""Phase 9: usage metering and plan limits, outbound webhooks (signatures, retries, replay,
tenancy), and the Google Sheets integration (OAuth, encrypted tokens, rows)."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.crypto import decrypt
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.billing import service as billing
from app.modules.calls.models import Call
from app.modules.campaigns.dispatcher import _org_limit, dispatch_once
from app.modules.conversations.models import UsageRecord
from app.modules.integrations import delivery, google_sheets
from app.modules.integrations.events import emit
from app.modules.integrations.models import WebhookEndpoint
from app.modules.integrations.signing import UnsafeUrl, check_resolves_public, check_url_shape
from app.modules.integrations.signing import verify as verify_signature
from app.modules.members.roles import Role
from app.modules.telephony.fake import FakeProvider
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, as_role, calling_hours, deps, ready_org, started
from app.tests.test_campaigns import count, org_with_contacts, play, statuses
from app.tests.test_dashboard import _version_id

pytestmark = pytest.mark.usefixtures("clean")

HOOK = "https://hooks.example.com/vkata"


async def set_plan(engine: AsyncEngine, org_id: uuid.UUID, code: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE subscriptions SET plan_id = p.id, "
                "status = CASE WHEN p.price_inr_month = 0 THEN 'trialing' ELSE 'active' END "
                "FROM plans p WHERE p.code = :c AND subscriptions.organization_id = :o"
            ),
            {"c": code, "o": org_id},
        )


async def add_call(
    engine: AsyncEngine,
    org: Org,
    *,
    ended: datetime,
    billed: int | None,
    duration: int | None = None,
    cost: str | None = None,
    status: str = "completed",
    to: str = "+919800000001",
) -> uuid.UUID:
    version = await _version_id(engine, org.agent_id)
    cid = uuid.uuid4()
    async with create_sessionmaker(engine)() as s:
        s.add(
            Call(
                id=cid,
                organization_id=org.id,
                agent_version_id=version,
                provider="fake",
                to_e164=to,
                status=status,
                outcome=status,
                idempotency_key=f"fx:{cid}",
                queued_at=ended - timedelta(minutes=5),
                dispatched_at=ended - timedelta(minutes=5),
                answered_at=ended - timedelta(seconds=duration or 0) if duration else None,
                ended_at=ended,
                duration_s=duration,
                billed_duration_s=billed,
                cost_amount=Decimal(cost) if cost else None,
                cost_currency="INR" if cost else None,
            )
        )
        await s.commit()
    return cid


# ---------- usage ----------


async def test_details_add_up_to_the_used_credits(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    other = await ready_org(client, factory)
    now = datetime.now(UTC)
    before = billing.month_start(now) - timedelta(days=1)
    await add_call(engine, org, ended=now, billed=90, duration=80)
    incoming = await add_call(engine, org, ended=now, billed=60, duration=60)
    await add_call(engine, org, ended=now, billed=None, status="no_answer")  # costs nothing
    await add_call(engine, org, ended=before, billed=240, duration=240)
    await add_call(engine, other, ended=now, billed=600, duration=600)
    async with create_sessionmaker(engine)() as s:
        await s.execute(text("UPDATE calls SET direction='inbound' WHERE id=:i"), {"i": incoming})
        s.add(UsageRecord(organization_id=org.id, call_id=None, metric=billing.CREDITS_SPENT,
                          quantity=Decimal(2), unit="credits", source="instant_page",
                          usage_date=now.date()))  # fmt: skip
        await s.commit()
    d = (await client.get(f"{API}/billing/details", headers=org.h)).json()
    assert [(x["key"], x["credits"], x["calls"]) for x in d["by_type"]] == [
        ("single", 1.5, 1),
        ("incoming", 1.0, 1),
    ]
    (agent,) = d["by_agent"]
    assert agent["key"] == str(org.agent_id) and (agent["credits"], agent["calls"]) == (2.5, 2)
    assert d["by_campaign"] == [] and d["other"][0]["key"] == "instant_page"
    assert d["used_credits"] == 4.5 and d["previous_used"] == 4.0
    assert datetime.fromisoformat(d["first_use_at"]) == now  # the pace counts from here


async def test_the_chart_shows_the_days_as_in_india(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    # 23:00 UTC on the 9th is half past four in the morning on the 10th.
    late = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
    await add_call(engine, org, ended=late, billed=90, duration=90)
    # Two in the morning in India on the first day of the month, on a day in the middle, and on
    # the day the month ends (1 December): before midnight UTC, so before the month's own edge.
    first = datetime(2026, 10, 31, 20, 30, tzinfo=UTC)
    await add_call(engine, org, ended=first, billed=60, duration=60)
    await add_call(engine, org, ended=first + timedelta(days=14), billed=120, duration=120)
    last = datetime(2026, 11, 30, 20, 30, tzinfo=UTC)
    await add_call(engine, org, ended=last, billed=180, duration=180)
    async with create_sessionmaker(engine)() as s:
        await set_tenant(s, org_id=org.id)
        days = await billing.daily_minutes(
            s, org.id, datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC)
        )
    found = {str(d["day"]): d["minutes"] for d in days}
    assert found["2026-11-10"] == 1.5 and found["2026-11-09"] == 0
    assert days[0] == {"day": "2026-11-01", "minutes": 1.0}
    assert found["2026-11-15"] == 2 and found["2026-11-14"] == 0
    assert days[-1] == {"day": "2026-12-01", "minutes": 3.0}


async def test_usage_totals_reconcile_with_call_records(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine, app_engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    d1 = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)
    d2 = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)
    c1 = await add_call(engine, org, ended=d1, billed=60, duration=55, cost="0.50")
    c2 = await add_call(engine, org, ended=d1, billed=None, duration=30)  # no billing: talk time
    c3 = await add_call(engine, org, ended=d2, billed=120, duration=100, cost="0.75")
    await add_call(engine, org, ended=d2, billed=None, status="no_answer")  # 0 seconds
    async with create_sessionmaker(engine)() as s:
        for cid, day, metric, qty, unit in [
            (c1, d1.date(), "stt_audio_seconds", "50.5", "seconds"),
            (c2, d1.date(), "stt_audio_seconds", "20", "seconds"),
            (c1, d1.date(), "llm_input_tokens", "1200", "tokens"),
            (c3, d2.date(), "tts_characters", "900", "characters"),
            (c3, d2.date(), "analysis_input_tokens", "5000", "tokens"),
        ]:
            s.add(UsageRecord(organization_id=org.id, call_id=cid, metric=metric,
                              quantity=Decimal(qty), unit=unit, usage_date=day))  # fmt: skip
        await s.commit()

    async def rebuild() -> None:
        async with create_sessionmaker(app_engine)() as s:
            await set_tenant(s, org_id=org.id)
            await billing.aggregate_daily(s, org.id, date(2026, 12, 1), date(2026, 12, 2))
            await s.commit()

    await rebuild()
    await rebuild()  # idempotent: replaces the range

    async with engine.connect() as conn:
        daily = {
            (str(d), m): (Decimal(q), int(n))
            for d, m, q, n in await conn.execute(
                text(
                    "SELECT usage_date, metric, quantity, calls FROM usage_daily "
                    "WHERE organization_id = :o"
                ),
                {"o": org.id},
            )
        }
        # Reconcile: every metric equals the sum of its source rows.
        call_s = (
            await conn.execute(
                text(
                    "SELECT sum(coalesce(billed_duration_s, duration_s, 0)) FROM calls "
                    "WHERE organization_id = :o"
                ),
                {"o": org.id},
            )
        ).scalar_one()
        rec: dict[str, Decimal] = dict(
            (
                await conn.execute(
                    text(
                        "SELECT metric, sum(quantity) FROM usage_records "
                        "WHERE organization_id = :o GROUP BY metric"
                    ),
                    {"o": org.id},
                )
            ).all()
        )
    assert daily[("2026-12-01", "call_minutes")] == (Decimal("1.500"), 2)  # 60 s + 30 s
    assert daily[("2026-12-02", "call_minutes")] == (Decimal("2.000"), 2)  # 120 s (+0 s call)
    assert daily[("2026-12-01", "telephony_cost")] == (Decimal("0.500"), 1)
    assert daily[("2026-12-02", "telephony_cost")] == (Decimal("0.750"), 1)
    assert daily[("2026-12-01", "stt_audio_seconds")] == (Decimal("70.500"), 2)
    minutes = sum(q for (_, m), (q, _) in daily.items() if m == "call_minutes")
    assert minutes == Decimal(int(call_s)) / 60
    for metric, total in rec.items():
        assert sum(q for (_, m), (q, _) in daily.items() if m == metric) == total
    assert len(daily) == 8

    # Live minutes (limits) agree with the daily table.
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        used = await billing.minutes_used(
            s, org.id, datetime(2026, 12, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC)
        )
    assert used == Decimal("3.50")


async def test_billing_page_and_plan_change(
    app: FastAPI,
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    app.state.settings = settings.model_copy(update={"billing_self_serve_plans": True})
    org = await ready_org(client, factory)
    await set_plan(engine, org.id, "trial")
    await add_call(engine, org, ended=datetime.now(UTC) - timedelta(minutes=1), billed=300)
    r = await client.get(f"{API}/billing", headers=org.h)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["plan"]["code"] == "trial" and b["status"] == "trialing"
    assert b["minutes"] == {"used": 5.0, "limit": 10}
    assert b["agents"] == {"used": 1, "limit": 1}
    assert b["seats"] == {"used": 1, "limit": 3}
    assert b["blocked"] is None and b["self_serve"] is True
    r = await client.post(f"{API}/billing/usage/refresh", headers=org.h)
    assert r.status_code == 200
    assert {u["metric"] for u in r.json()["usage"]} == {"call_minutes"}

    admin = await as_role(factory, org, Role.ADMIN)
    r = await client.post(f"{API}/billing/plan", json={"code": "growth"}, headers=admin)
    assert r.status_code == 403
    r = await client.post(f"{API}/billing/plan", json={"code": "starter"}, headers=org.h)
    assert r.status_code == 200 and r.json()["code"] == "starter"
    b = (await client.get(f"{API}/billing", headers=org.h)).json()
    assert b["plan"]["code"] == "starter" and b["status"] == "active"
    assert (
        await count(engine, "SELECT count(*) FROM audit_logs WHERE action = 'billing.plan_changed'")
        == 1
    )
    viewer = await as_role(factory, org, Role.VIEWER)
    assert (await client.get(f"{API}/billing", headers=viewer)).status_code == 200


# ---------- limits ----------


async def test_minutes_limit_blocks_dispatch(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 2)
    await set_plan(engine, org.id, "trial")  # 10 minutes
    c = await started(client, org)
    used = await add_call(engine, org, ended=calling_hours() - timedelta(hours=1), billed=10 * 60)
    stats = await dispatch_once(deps(app_engine, settings))
    assert stats.dialled == 0 and stats.plan_blocked == 1
    assert await statuses(engine, c["id"]) == {"queued": 2}  # waiting, not failed
    b = (await client.get(f"{API}/billing", headers=org.h)).json()
    assert b["blocked"] == "minutes_exhausted" and "used up" in b["blocked_message"]

    # A bigger plan lets the same campaign go on.
    await set_plan(engine, org.id, "starter")
    stats = await dispatch_once(deps(app_engine, settings))
    assert stats.dialled == 2
    assert used


async def test_concurrency_agents_and_seats_limits(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine, settings: ApiSettings
) -> None:
    org = await ready_org(client, factory)
    await set_plan(engine, org.id, "trial")
    async with create_sessionmaker(engine)() as s:
        roomy = settings.model_copy(update={"org_default_max_concurrent": 50})
        assert await _org_limit(s, roomy, org.id) == 2  # the plan's limit wins
        await set_plan(engine, org.id, "starter")
        assert await _org_limit(s, roomy, org.id) == 5
        assert await _org_limit(s, settings, org.id) == 2  # the deployment cap wins
    await set_plan(engine, org.id, "trial")  # 1 agent, 3 seats

    body = {"name": "Second", "config": {}}
    r = await client.post(f"{API}/agents", json=body, headers=org.h)
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_limit_agents"

    for i in range(2):
        r = await client.post(
            f"{API}/orgs/current/invitations",
            json={"email": f"p{i}@example.com", "role": "agent"},
            headers=org.h,
        )
        assert r.status_code == 201, r.text
    r = await client.post(
        f"{API}/orgs/current/invitations",
        json={"email": "p9@example.com", "role": "agent"},
        headers=org.h,
    )
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_limit_seats"
    # Re-inviting someone already invited replaces the old link: no extra seat.
    r = await client.post(
        f"{API}/orgs/current/invitations",
        json={"email": "p0@example.com", "role": "agent"},
        headers=org.h,
    )
    assert r.status_code == 201, r.text


# ---------- webhooks ----------


async def _endpoint(
    client: httpx.AsyncClient, org: Org, events: list[str] | None = None
) -> dict[str, Any]:
    r = await client.post(
        f"{API}/webhooks/endpoints",
        json={"url": HOOK, "description": "CRM", "events": events or ["call.completed"]},
        headers=org.h,
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def _no_secrets(text_: str, *secrets: str) -> None:
    for s in secrets:
        assert s not in text_


async def test_endpoint_secret_shown_once_and_urls_checked(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    created = await _endpoint(client, org)
    secret = created["secret"]
    assert secret.startswith("whsec_") and created["secret_hint"] == "…" + secret[-4:]
    listed = await client.get(f"{API}/webhooks/endpoints", headers=org.h)
    assert listed.status_code == 200 and "secret" not in listed.json()[0]
    _no_secrets(listed.text, secret)
    async with engine.connect() as conn:
        stored = (
            await conn.execute(text("SELECT secret_encrypted FROM webhook_endpoints"))
        ).scalar_one()
    assert secret not in stored  # encrypted at rest

    for bad in ("http://hooks.example.com/x", "https://localhost/x", "https://10.1.2.3/x",
                "https://user:pw@hooks.example.com/x", "ftp://hooks.example.com",
                "https://[abc", "https://example.com:99999/x", "https://example..com/",
                "https://exa mple.com/", f"https://{'a' * 70}.example.com/"):  # fmt: skip
        r = await client.post(
            f"{API}/webhooks/endpoints",
            json={"url": bad, "events": ["call.completed"]},
            headers=org.h,
        )
        assert r.status_code == 422, bad

    manager = await as_role(factory, org, Role.MANAGER)
    assert (await client.get(f"{API}/webhooks/endpoints", headers=manager)).status_code == 403
    other = await ready_org(client, factory)
    r = await client.patch(
        f"{API}/webhooks/endpoints/{created['id']}", json={"active": False}, headers=other.h
    )
    assert r.status_code == 404
    assert (await client.get(f"{API}/webhooks/endpoints", headers=other.h)).json() == []

    rotated = await client.post(
        f"{API}/webhooks/endpoints/{created['id']}/rotate-secret", headers=org.h
    )
    assert rotated.status_code == 200 and rotated.json()["secret"] != secret


async def test_url_safety_at_send_time() -> None:
    with pytest.raises(UnsafeUrl):
        check_url_shape("https://192.168.1.10/hook", allow_private=False)
    assert check_url_shape("http://localhost:9000/hook", allow_private=True)
    with pytest.raises(UnsafeUrl):  # an IP literal resolves to itself: no network needed
        await check_resolves_public("https://127.0.0.1/hook", allow_private=False)


async def test_an_address_nobody_can_send_to_fails_once(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    """Saved before such addresses were refused: it was tried again every two minutes for ever,
    and the log showed no reason."""
    org = await ready_org(client, factory)
    ep = await _endpoint(client, org)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE webhook_endpoints SET url = 'https://1.1.1.1:99999/x'"))
    r = await client.post(f"{API}/webhooks/endpoints/{ep['id']}/test", headers=org.h)
    assert r.status_code == 202
    async with Receiver().client() as http:
        now = datetime.now(UTC) + timedelta(seconds=1)
        assert await _deliver_due(app_engine, settings, http, now) == ["failed"]
    log = (await client.get(f"{API}/webhooks/deliveries", headers=org.h)).json()["items"][0]
    assert log["last_error"] == "The web address is not valid."


class Receiver:
    """A MockTransport endpoint: records requests, answers with the scripted statuses."""

    def __init__(self, *statuses: int) -> None:
        self.statuses = list(statuses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        code = self.statuses.pop(0) if self.statuses else 200
        return httpx.Response(code, json={"ok": code < 300})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


async def _deliver_due(
    app_engine: AsyncEngine, settings: ApiSettings, http: httpx.AsyncClient, now: datetime
) -> list[str]:
    sm = create_sessionmaker(app_engine)
    out = []
    for org_id, delivery_id in await delivery.claim(sm, now):
        async with sm() as s:
            await set_tenant(s, org_id=org_id)
            out.append(await delivery.deliver(s, settings, http, delivery_id, now))
    return out


async def test_call_completed_webhook_is_signed_and_retried(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1)
    ep = await _endpoint(client, org)
    c = await started(client, org)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    for req in provider.dialled:
        await play(app_engine, settings, org, req.call_id)
    assert await statuses(engine, c["id"]) == {"completed": 1}
    assert (
        await count(
            engine, "SELECT count(*) FROM outbound_deliveries WHERE event_type = 'call.completed'"
        )
        == 1
    )

    send = settings.model_copy(
        update={"webhook_allow_private_urls": True, "webhook_max_attempts": 3}
    )
    rx = Receiver(500, 503, 500)
    async with rx.client() as http:
        now = calling_hours() + timedelta(seconds=1)  # the event is due when the call ended
        assert await _deliver_due(app_engine, send, http, now) == ["retrying"]
        # Not due again until the backoff (1 minute) has passed.
        assert await _deliver_due(app_engine, send, http, now + timedelta(seconds=30)) == []
        # Copies of the job that waited behind a busy worker don't use up the tries.
        async with create_sessionmaker(engine)() as s:
            waiting = (await s.execute(text("SELECT id FROM outbound_deliveries"))).scalar_one()
        for _ in range(5):
            async with create_sessionmaker(app_engine)() as s:
                await set_tenant(s, org_id=org.id)
                assert await delivery.deliver(s, send, http, waiting, now) == "retrying"
        assert len(rx.requests) == 1
        now += timedelta(seconds=61)
        assert await _deliver_due(app_engine, send, http, now) == ["retrying"]
        now += timedelta(seconds=301)
        assert await _deliver_due(app_engine, send, http, now) == ["failed"]  # 3rd = last
        assert await _deliver_due(app_engine, send, http, now + timedelta(days=1)) == []

    # Every attempt was signed with the endpoint's secret over the raw body.
    assert len(rx.requests) == 3
    first = rx.requests[0]
    ts = int(first.headers["X-Vkata-Timestamp"])
    assert verify_signature(
        ep["secret"], ts, first.content, first.headers["X-Vkata-Signature"], int(time.time())
    )
    assert not verify_signature(
        "whsec_wrong", ts, first.content, first.headers["X-Vkata-Signature"], int(time.time())
    )
    assert not verify_signature(
        ep["secret"], ts, first.content, first.headers["X-Vkata-Signature"], ts + 600
    )
    body = json.loads(first.content)
    assert body["type"] == "call.completed" and body["data"]["status"] == "completed"
    assert body["data"]["id"] == str(provider.dialled[0].call_id)
    assert {r.headers["X-Vkata-Event-Id"] for r in rx.requests} == {body["id"]}

    log = (await client.get(f"{API}/webhooks/deliveries", headers=org.h)).json()
    assert log["total"] == 1
    d = log["items"][0]
    assert d["status"] == "failed" and d["attempts"] == 3 and d["last_status_code"] == 500
    assert d["target"] == HOOK

    # Replay: a new delivery, same event id, sent and succeeded.
    r = await client.post(f"{API}/webhooks/deliveries/{d['id']}/replay", headers=org.h)
    assert r.status_code == 202 and r.json()["replay_of"] == d["id"]
    rx2 = Receiver(204)
    async with rx2.client() as http:
        assert await _deliver_due(app_engine, send, http, datetime.now(UTC)) == ["succeeded"]
    assert rx2.requests[0].headers["X-Vkata-Event-Id"] == body["id"]
    other = await ready_org(client, factory)
    r = await client.post(f"{API}/webhooks/deliveries/{d['id']}/replay", headers=other.h)
    assert r.status_code == 404
    assert (await client.get(f"{API}/webhooks/deliveries", headers=other.h)).json()["total"] == 0


async def test_unsubscribed_and_inactive_endpoints_get_nothing(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine, app_engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    ep = await _endpoint(client, org, ["followup.created"])
    call_id = await add_call(engine, org, ended=datetime.now(UTC), billed=10)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        assert await emit(s, org.id, "call.completed", {"call_id": str(call_id)}) == 0
        await s.commit()
    await client.patch(
        f"{API}/webhooks/endpoints/{ep['id']}", json={"active": False}, headers=org.h
    )
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        assert await emit(s, org.id, "followup.created", {"followup_id": str(uuid.uuid4())}) == 0
        await s.rollback()


async def test_test_event_and_unsafe_address_fails_without_retry(
    client: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine, settings: ApiSettings
) -> None:
    org = await ready_org(client, factory)
    ep = await _endpoint(client, org)
    r = await client.post(f"{API}/webhooks/endpoints/{ep['id']}/test", headers=org.h)
    assert r.status_code == 202 and r.json()["event_type"] == "webhook.test"
    rx = Receiver(200)
    async with rx.client() as http:
        # hooks.example.com resolves at send time; force a private answer with an IP literal.
        r = await client.patch(
            f"{API}/webhooks/endpoints/{ep['id']}", json={"url": "https://8.8.8.8/x"}, headers=org.h
        )
        assert r.status_code == 200
        ok = settings.model_copy(update={"webhook_allow_private_urls": False})
        assert await _deliver_due(app_engine, ok, http, datetime.now(UTC)) == ["succeeded"]
        assert json.loads(rx.requests[0].content)["type"] == "webhook.test"
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        e = await s.get(WebhookEndpoint, uuid.UUID(ep["id"]))
        assert e is not None
        e.url = "https://127.0.0.1/x"  # as if DNS now pointed inside
        await s.commit()
    await client.post(f"{API}/webhooks/endpoints/{ep['id']}/test", headers=org.h)
    async with Receiver().client() as http:
        assert await _deliver_due(app_engine, ok, http, datetime.now(UTC)) == ["failed"]


# ---------- Google Sheets ----------


class FakeGoogle:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.token_n = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911
        url = str(request.url)
        body: Any = request.content.decode() if request.content else ""
        self.calls.append((request.method, url.split("?", maxsplit=1)[0], body))
        if url.startswith(google_sheets.TOKEN_URL):
            self.token_n += 1
            form = parse_qs(body)
            if form.get("grant_type") == ["authorization_code"]:
                assert form["code_verifier"][0]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "ya29.first",
                        "refresh_token": "1//refresh-secret",
                        "expires_in": 3600,
                    },
                )
            return httpx.Response(
                200, json={"access_token": f"ya29.refreshed{self.token_n}", "expires_in": 3600}
            )
        if url.startswith(google_sheets.USERINFO_URL):
            return httpx.Response(200, json={"email": "sales@example.com"})
        if url == google_sheets.SHEETS_URL:
            return httpx.Response(
                200,
                json={
                    "spreadsheetId": "sheet123",
                    "spreadsheetUrl": "https://docs.google.com/spreadsheets/d/sheet123",
                },
            )
        if ":append" in url:
            return httpx.Response(200, json={"updates": {"updatedRows": 1}})
        if url.startswith(google_sheets.REVOKE_URL):
            return httpx.Response(200)
        return httpx.Response(404)


async def test_google_sheets_connect_deliver_disconnect(  # noqa: PLR0915  (one flow, end to end)
    client: httpx.AsyncClient,
    app: FastAPI,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    connect = f"{API}/integrations/google-sheets/connect"
    it = (await client.get(f"{API}/integrations", headers=org.h)).json()[0]
    assert it["has_client"] is False and it["redirect_url"] == settings.google_oauth_redirect_url
    # Nothing saved yet, so the business must give its own client.
    assert (await client.post(connect, json={}, headers=org.h)).status_code == 422
    bad = {"client_id": "not-a-client", "client_secret": "x"}
    assert (await client.post(connect, json=bad, headers=org.h)).status_code == 422
    keys = {
        "client_id": "1-org.apps.googleusercontent.com",
        "client_secret": "shh-client-secret",
    }
    google = FakeGoogle()
    app.state.outbound_http = httpx.AsyncClient(transport=httpx.MockTransport(google))
    try:
        manager = await as_role(factory, org, Role.MANAGER)
        assert (await client.post(connect, json=keys, headers=manager)).status_code == 403
        r = await client.post(connect, json=keys, headers=org.h)
        assert r.status_code == 200
        _no_secrets(r.text, "shh-client-secret")
        q = parse_qs(urlsplit(r.json()["authorize_url"]).query)
        assert q["client_id"] == [keys["client_id"]]
        assert q["scope"] == [google_sheets.SCOPES] and q["code_challenge_method"] == ["S256"]
        state = q["state"][0]

        r = await client.get(
            f"{API}/integrations/google-sheets/callback", params={"state": state, "code": "abc"}
        )
        assert r.status_code == 303 and r.headers["location"].endswith(
            "/integrations?connected=google_sheets"
        )
        # The state is single use.
        r = await client.get(
            f"{API}/integrations/google-sheets/callback", params={"state": state, "code": "abc"}
        )
        assert "error=expired" in r.headers["location"]
        header_rows = [c for c in google.calls if ":append" in c[1]]
        assert len(header_rows) == 1 and "Call ID" in header_rows[0][2]

        listed = await client.get(f"{API}/integrations", headers=org.h)
        it = listed.json()[0]
        assert it["status"] == "connected" and it["account_email"] == "sales@example.com"
        assert it["spreadsheet_url"].endswith("sheet123") and it["events"] == ["call.analyzed"]
        _no_secrets(listed.text, "ya29", "refresh-secret", "shh-client-secret")
        async with engine.connect() as conn:
            stored = (
                await conn.execute(text("SELECT credentials_encrypted FROM integrations"))
            ).scalar_one()
        assert it["has_client"] is True
        # Saved for this business: its other Google app needs no keys. Another business does.
        again = await client.post(
            f"{API}/integrations/google-calendar/connect", json={}, headers=org.h
        )
        assert "1-org.apps" in again.json()["authorize_url"]
        stranger = await ready_org(client, factory)
        assert (await client.post(connect, json={}, headers=stranger.h)).status_code == 422
        assert "refresh-secret" not in stored and "shh-client-secret" not in stored
        assert "refresh-secret" in decrypt(settings, stored)

        # call.analyzed -> one row, phone masked by default; an expired token is refreshed.
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE integrations SET credentials_encrypted = :c"), {"c": stored}
            )
        call_id = await add_call(engine, org, ended=datetime.now(UTC), billed=30, duration=30)
        async with create_sessionmaker(app_engine)() as s:
            await set_tenant(s, org_id=org.id)
            assert await emit(s, org.id, "call.analyzed", {"call_id": str(call_id)}) == 1
            await s.commit()
        later = datetime.now(UTC) + timedelta(hours=2)  # the access token has expired
        async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as http:
            assert await _deliver_due(app_engine, settings, http, later) == ["succeeded"]
        appended = [c for c in google.calls if ":append" in c[1]]
        assert len(appended) == 2
        row = json.loads(appended[1][2])["values"][0]
        assert row[0] == "call.analyzed" and row[3] == "+91******0001" and row[-1] == str(call_id)
        assert any(
            c[1] == google_sheets.TOKEN_URL
            and "grant_type=refresh_token" in c[2]
            and "shh-client-secret" in c[2]
            for c in google.calls
        )

        r = await client.patch(
            f"{API}/integrations/google-sheets", json={"include_phone": True}, headers=org.h
        )
        assert r.status_code == 200 and r.json()["include_phone"] is True
        _no_secrets(r.text, "ya29", "refresh-secret")

        r = await client.delete(f"{API}/integrations/google-sheets", headers=org.h)
        assert r.status_code == 200 and r.json()["status"] == "disconnected"
        assert any(c[1] == google_sheets.REVOKE_URL for c in google.calls)
        async with engine.connect() as conn:
            assert (
                await conn.execute(text("SELECT credentials_encrypted FROM integrations"))
            ).scalar_one() is None
        other = await ready_org(client, factory)
        assert (await client.get(f"{API}/integrations", headers=other.h)).json()[0][
            "status"
        ] == "disconnected"
    finally:
        await app.state.outbound_http.aclose()
        app.state.outbound_http = None


async def test_other_apps_need_a_confirmed_email(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    """A sign-up with somebody else's email could otherwise leave a webhook behind for good."""
    org = await ready_org(client, factory)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET email_verified_at = NULL"))
    for path, body in (
        ("/webhooks/endpoints", {"url": HOOK, "events": ["call.completed"]}),
        ("/integrations/slack/connect", {"webhook_url": "https://hooks.slack.com/services/T/B/x"}),
    ):
        r = await client.post(f"{API}{path}", json=body, headers=org.h)
        assert (r.status_code, r.json()["error"]["code"]) == (403, "email_not_verified")
