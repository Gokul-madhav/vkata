"""Shared set-up for Phase 4 tests: an org that may legally call (published agent, approved
compliance profile, declared 1601 number) and consented contacts, all through the public API."""

from __future__ import annotations

import itertools
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.modules.campaigns.dispatcher import Deps
from app.modules.compliance.dnd import DndChecker, StaticDnd
from app.modules.members.roles import Role
from app.modules.telephony.fake import FakeProvider
from app.tests.conftest import Factory

API = "/api/v1"
READY_AGENT: dict[str, Any] = {
    "primary_objective": "Book a site visit.",
    "greeting": "Hello! This is Asha from Sunrise Homes.",
    "ai_disclosure_line": "This is an AI assistant.",
    "recording_disclosure_line": "This call is recorded.",
}
PROFILE: dict[str, Any] = {
    "kyc_status": "approved",
    "kyc_document_type": "gst",
    "a2p_declaration_status": "confirmed",
    "a2p_declared_at": "2026-11-20",
    "dlt_pe_id": "1101234567",
    "is_bfsi": False,
}
IST = ZoneInfo("Asia/Kolkata")
_NUMBERS = itertools.count(100_000)  # calling numbers are unique across orgs


@dataclass
class Org:
    id: uuid.UUID
    h: dict[str, str]  # owner headers
    agent_id: str
    number_id: str


def mobile(n: int, last: int = 0) -> str:
    """A valid Indian mobile number; `last` picks the FakeProvider outcome (0-5 complete,
    6 no answer, 7 busy, 8 failed, 9 rejected)."""
    return f"+9198{n:07d}{last}"


async def ready_org(
    client: httpx.AsyncClient,
    factory: Factory,
    *,
    profile: dict[str, Any] | None = None,
    agent: dict[str, Any] | None = None,
) -> Org:
    user = await factory.user()
    org_id = await factory.org(user)
    h = factory.headers(user, org_id)
    r = await client.post(
        f"{API}/agents", json={"name": "Asha", "config": agent or READY_AGENT}, headers=h
    )
    assert r.status_code == 201, r.text
    agent_id = r.json()["id"]
    r = await client.post(f"{API}/agents/{agent_id}/publish", json={}, headers=h)
    assert r.status_code in (200, 201), r.text
    r = await client.put(f"{API}/compliance/profile", json=profile or PROFILE, headers=h)
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/phone-numbers",
        json={
            "number": f"1601{next(_NUMBERS):06d}",
            "a2p_declared": True,
            "dlt_header_status": "approved",
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    return Org(id=org_id, h=h, agent_id=agent_id, number_id=r.json()["id"])


async def contact(
    client: httpx.AsyncClient,
    org: Org,
    phone: str,
    *,
    purpose: str | None = "service",
    tags: list[str] | None = None,
    dlt_registered: bool = True,
) -> dict[str, Any]:
    r = await client.post(
        f"{API}/contacts", json={"phone": phone, "tags": tags or []}, headers=org.h
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    if purpose:
        r = await client.post(
            f"{API}/contacts/{body['id']}/consents",
            json={
                "purpose": purpose,
                "source": "web_form",
                "evidence_ref": "form-123",
                "dlt_registered": dlt_registered,
            },
            headers=org.h,
        )
        assert r.status_code == 201, r.text
    return body


def campaign_body(org: Org, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Site visits",
        "agent_id": org.agent_id,
        "phone_number_id": org.number_id,
        "call_category": "service",
        "audience": {"all": True},
        "window_start": "09:00",
        "window_end": "21:00",
        "weekdays": [0, 1, 2, 3, 4, 5, 6],
        "max_concurrent": 5,
        "max_attempts": 2,
        "retry_interval_min": 5,
    }
    body.update(over)
    return body


async def campaign(client: httpx.AsyncClient, org: Org, **over: Any) -> dict[str, Any]:
    r = await client.post(f"{API}/campaigns", json=campaign_body(org, **over), headers=org.h)
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


async def started(client: httpx.AsyncClient, org: Org, **over: Any) -> dict[str, Any]:
    c = await campaign(client, org, **over)
    r = await client.post(f"{API}/campaigns/{c['id']}/start", headers=org.h)
    assert r.status_code == 202, r.text
    body: dict[str, Any] = r.json()["campaign"]
    return body


def calling_hours() -> datetime:
    """Tomorrow 10:30 in India: inside every test window and after every job's due time,
    whatever the wall clock says when the tests run."""
    tomorrow = datetime.now(IST).date() + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, 10, 30, tzinfo=IST).astimezone(UTC)


def deps(
    app_engine: AsyncEngine,
    settings: ApiSettings,
    *,
    provider: FakeProvider | None = None,
    now: datetime | None = None,
    dnd: DndChecker | None = None,
    redis: Redis | None = None,
) -> Deps:
    at = now or calling_hours()
    return Deps(
        sessionmaker=create_sessionmaker(app_engine),
        redis=redis or Redis.from_url(settings.redis_url),
        settings=settings,
        provider=provider or FakeProvider(),
        dnd=dnd or StaticDnd("clear"),
        now=lambda: at,
    )


async def as_role(factory: Factory, org: Org, role: Role) -> dict[str, str]:
    user, _ = await factory.user_in(org.id, role)
    return factory.headers(user, org.id)
