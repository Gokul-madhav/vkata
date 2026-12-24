"""Emails to the platform admins when calls start failing (platform_admin/alarms.py)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.email import EmailMessage
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.modules.calls.models import Call
from app.modules.campaigns.dispatcher import dispatch_once
from app.modules.platform_admin.alarms import MAILED, SEEN, check_alarms, note_problem, problem_in
from app.modules.telephony.base import DialRequest, DialResult, ProviderError
from app.modules.telephony.fake import FakeProvider
from app.tests import test_voice_internal as vi
from app.tests.conftest import Factory, MemoryEmailSender
from app.tests.phase4 import Org, contact, deps, mobile, ready_org, started
from app.tests.test_dashboard import _version_id
from app.tests.test_voice_internal import live_call, svc

pytestmark = pytest.mark.usefixtures("clean")
provider = vi.provider
vsettings = vi.vsettings
vapp = vi.vapp
vclient = vi.vclient
NOW = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)
BOSS = "boss@vakta.example"


@pytest.fixture
async def redis(settings: ApiSettings) -> AsyncIterator[Redis]:
    r = Redis.from_url(settings.redis_url)
    yield r
    await r.aclose()


@pytest.fixture
def ops(settings: ApiSettings) -> ApiSettings:
    return settings.model_copy(update={"platform_admin_emails": BOSS})


async def ended(
    engine: AsyncEngine, org: Org, n: int, status: str, at: datetime, cause: str = "", why: str = ""
) -> None:
    version = await _version_id(engine, org.agent_id)
    async with create_sessionmaker(engine)() as s:
        for _ in range(n):
            s.add(
                Call(
                    organization_id=org.id,
                    agent_version_id=version,
                    provider="fake",
                    to_e164="+919800000001",
                    status=status,
                    outcome=status,
                    idempotency_key=f"al:{uuid.uuid4()}",
                    queued_at=at,
                    dispatched_at=at,
                    answered_at=at if status == "completed" else None,
                    ended_at=at,
                    hangup_cause=cause or None,
                    end_reason=why or None,
                )
            )
        await s.commit()


@pytest.mark.parametrize(
    ("message", "problem"),
    [
        ("plivo 401: Could not verify your access level", "signin"),
        ("plivo 402: insufficient credits", "credits"),
        ("The Anthropic API key was rejected.", "signin"),
        ("The Anthropic credit balance is too low.", "credits"),
        ("plivo 400: 'to' is not a valid number", None),
        ("plivo 429: too many requests", None),
        ("plivo unreachable (ConnectError)", None),
        ("The model provider returned HTTP 529.", None),
    ],
)
def test_only_trouble_with_our_account_counts(message: str, problem: str | None) -> None:
    assert problem_in(message) == problem


async def test_many_failed_calls_give_one_email_and_one_when_it_works_again(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    ops: ApiSettings,
    redis: Redis,
) -> None:
    org = await ready_org(client, factory)
    sm, mail = create_sessionmaker(app_engine), MemoryEmailSender()
    soon = NOW - timedelta(minutes=5)
    await ended(engine, org, 6, "no_answer", soon)
    await ended(engine, org, 6, "failed", soon, "Invalid Destination Address")
    await ended(engine, org, 4, "failed", soon - timedelta(hours=1), "Network Error")
    assert await check_alarms(sm, redis, mail, ops, NOW) == []  # their side, or long ago

    await ended(engine, org, 17, "failed", soon, "Network Error")  # 17 of 29: under 60%
    assert await check_alarms(sm, redis, mail, ops, NOW) == []
    await ended(engine, org, 2, "completed", soon, why="technical")
    assert await check_alarms(sm, redis, mail, ops, NOW) == ["calls"]
    assert await check_alarms(sm, redis, mail, ops, NOW + timedelta(minutes=1)) == []
    assert [m.to for m in mail.sent] == [BOSS]
    assert "19 of 31" in mail.sent[0].text
    assert "+91" not in mail.sent[0].text

    later = NOW + timedelta(minutes=40)
    assert await check_alarms(sm, redis, mail, ops, later) == []  # silence is not "works again"
    await ended(engine, org, 1, "completed", later)
    assert await check_alarms(sm, redis, mail, ops, later) == ["calls solved"]
    assert mail.sent[-1].subject == "Vakta: calls work again"
    assert await check_alarms(sm, redis, mail, ops, later) == []
    # Again within six hours: no second email.
    await ended(engine, org, 9, "failed", later, "Network Error")
    assert await check_alarms(sm, redis, mail, ops, later) == []
    assert 0 < await redis.ttl(MAILED + "calls") <= 6 * 3600


async def test_a_mail_server_that_is_down_gets_the_alarm_again(
    app_engine: AsyncEngine, ops: ApiSettings, redis: Redis
) -> None:
    class Down(MemoryEmailSender):
        async def send(self, message: EmailMessage) -> bool:
            return False

    sm, mail = create_sessionmaker(app_engine), MemoryEmailSender()
    await note_problem(redis, "claude", "signin")
    assert await check_alarms(sm, redis, Down(), ops) == []
    assert await check_alarms(sm, redis, mail, ops) == ["claude:signin"]
    assert "Claude" in mail.sent[0].subject


async def test_plivo_refusing_our_key_is_mailed_at_once(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    ops: ApiSettings,
    redis: Redis,
) -> None:
    class Refusing(FakeProvider):
        async def dial(self, request: DialRequest) -> DialResult:
            raise ProviderError("plivo 401: Could not verify your access level")

    org = await ready_org(client, factory)
    await contact(client, org, mobile(1))
    await started(client, org)
    assert (await dispatch_once(deps(app_engine, ops, provider=Refusing()))).failed == 1
    mail = MemoryEmailSender()
    sent = await check_alarms(create_sessionmaker(app_engine), redis, mail, ops)
    assert sent == ["plivo:signin"]
    assert "Plivo" in mail.sent[0].subject and "+91" not in mail.sent[0].text


async def test_the_voice_engine_can_report_a_vendor_problem(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
    redis: Redis,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    url, h = f"/internal/v1/calls/{call_id}/events", svc(vsettings, org.id, call_id)
    for detail in ("sarvam:credits", "nobody:credits", "whatever"):
        body = {"type": "vendor_problem", "detail": detail}
        assert (await vclient.post(url, json=body, headers=h)).status_code == 200
    assert list(await redis.hgetall(SEEN)) == [b"sarvam:credits"]
