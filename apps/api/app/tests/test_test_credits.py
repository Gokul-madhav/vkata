"""Testing an agent uses credits: text = the AI's cost, web call = AI + listening + voice, turned
into credits with the plan's price per minute. Phone tests are ordinary call minutes."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.llm import FakeChat
from app.core.settings import ApiSettings
from app.modules.agents.voice_test import TEST_TICKET_PREFIX
from app.tests.conftest import Factory
from app.tests.test_internal import token
from app.tests.test_test_chat import say, setup_agent

pytestmark = pytest.mark.usefixtures("clean")
API = "/api/v1"


async def spent(engine: AsyncEngine, org: uuid.UUID) -> list[tuple[str, Decimal]]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT source, quantity FROM usage_records WHERE organization_id = :o "
                "AND metric = 'credits_spent' ORDER BY created_at"
            ),
            {"o": org},
        )
        return [(r[0], r[1]) for r in rows]


async def set_plan(engine: AsyncEngine, org: uuid.UUID, code: str) -> None:
    async with engine.begin() as conn:
        done = await conn.execute(
            text(
                "UPDATE subscriptions SET plan_id = (SELECT id FROM plans WHERE code = :c) "
                "WHERE organization_id = :o"
            ),
            {"c": code, "o": org},
        )
        assert done.rowcount == 1


async def test_text_test_costs_the_ai_only(
    client: httpx.AsyncClient, factory: Factory, chat: FakeChat, engine: AsyncEngine
) -> None:
    h, org, agent = await setup_agent(client, factory)
    r = await client.post(f"{API}/agents/{agent}/test/chat", json=say("Hello"), headers=h)
    assert r.status_code == 200, r.text
    rows = await spent(engine, org)
    assert [s for s, _ in rows] == ["test_chat"] and rows[0][1] > 0
    assert r.json()["credits"] == float(rows[0][1])
    details = (await client.get(f"{API}/billing/details", headers=h)).json()
    assert [o["key"] for o in details["other"]] == ["test_chat"]


async def test_web_call_costs_ai_and_voice_by_plan_once(
    client: httpx.AsyncClient,
    app: FastAPI,
    factory: Factory,
    engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    h, org, agent = await setup_agent(client, factory)
    await set_plan(engine, org, "starter")  # 4999 rupees for 1000 minutes: 4.999 a credit
    r = await client.post(f"{API}/agents/{agent}/test/voice-session", json={}, headers=h)
    assert r.status_code == 200, r.text
    ticket = json.loads(await app.state.redis.get(TEST_TICKET_PREFIX + r.json()["ticket"]))
    body: dict[str, Any] = {
        "test_id": ticket["test_id"],
        "usage": {
            "call_seconds": 120,
            "stt_audio_seconds": 120,  # 2 min x 0.49 = 0.98
            "llm_input_tokens": 1_000_000,  # 0.10 USD x 88 = 8.80
            "llm_output_tokens": 0,
            "llm_cache_read_tokens": 0,
            "tts_characters": 1000,  # v4-flash: 2.00
        },
        "sources": {
            "stt": "sarvam:saaras:v3",
            "llm": "anthropic:claude-haiku-5-5",
            "tts": "sarvam:bulbul:v4-flash",
        },
    }
    auth = {"Authorization": f"Bearer {token(settings, org)}"}
    for _ in range(2):  # the voice engine may report twice
        r = await client.post("/internal/v1/test-usage", json=body, headers=auth)
        assert r.status_code == 200, r.text
    rate = settings.cost_usd_inr * Decimal("0.10")
    rupees = Decimal("0.98") + rate + Decimal("2.00")
    rows = await spent(engine, org)
    assert [s for s, _ in rows] == ["test_voice"]
    assert abs(rows[0][1] - rupees / Decimal("4.999")) <= Decimal("0.001")
    assert (await client.post("/internal/v1/test-usage", json=body)).status_code == 401


async def test_no_credits_left_no_test(
    client: httpx.AsyncClient, factory: Factory, chat: FakeChat, engine: AsyncEngine
) -> None:
    h, org, agent = await setup_agent(client, factory)
    await set_plan(engine, org, "trial")  # 100 credits
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO usage_records (id, organization_id, metric, quantity, unit, source, "
                "usage_date) VALUES (:i, :o, 'credits_spent', 100, 'credits', 'x', CURRENT_DATE)"
            ),
            {"i": uuid.uuid4(), "o": org},
        )
    r = await client.post(f"{API}/agents/{agent}/test/chat", json=say("Hello"), headers=h)
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_minutes_exhausted"
    r = await client.post(f"{API}/agents/{agent}/test/voice-session", json={}, headers=h)
    assert r.status_code == 402
