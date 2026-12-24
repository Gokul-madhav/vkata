"""Phase 7: post-call analysis, corrections, follow-up rules, dataset export, erasure."""

from __future__ import annotations

import copy
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.analysis.analyzer import AnalysisError, FakeAnalyzer
from app.modules.analysis.models import CallAnalysis
from app.modules.analysis.rules import followups_for
from app.modules.analysis.schema import OUTPUT_SCHEMA, CallAnalysisResult, check_evidence
from app.modules.analysis.service import analyse_call, claim
from app.modules.calls.models import Call
from app.modules.calls.state import apply_transition
from app.modules.members.roles import Role
from app.tests import test_voice_internal as vi
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, as_role
from app.tests.test_telephony import count
from app.tests.test_voice_internal import live_call, svc

pytestmark = pytest.mark.usefixtures("clean")
# The Phase 6 app with a fake provider and Plivo-like settings.
provider = vi.provider
vsettings = vi.vsettings
vapp = vi.vapp
vclient = vi.vclient

TRANSCRIPT = [
    {"seq": 0, "speaker": "agent", "text": "Hello! This is Asha from Sunrise Homes."},
    {"seq": 1, "speaker": "caller", "text": "Haan, I want a 2BHK near Gachibowli."},
    {"seq": 2, "speaker": "agent", "text": "Great. Shall someone call you back?"},
    {"seq": 3, "speaker": "caller", "text": "Yes, call me tomorrow evening please."},
]


def label(value: str, conf: float = 0.8, evidence: list[Any] | None = None) -> dict[str, Any]:
    return {"value": value, "confidence": conf, "evidence": evidence or []}


def good_reply() -> dict[str, Any]:
    return {
        "outcome": label(
            "callback_requested", 0.9, [{"seq": 3, "quote": "call me tomorrow evening"}]
        ),
        "buying_intent": label(
            "medium",
            0.7,
            [
                {"seq": 1, "quote": "I want a 2BHK near Gachibowli"},
                {"seq": 1, "quote": "a quote that was never said"},  # dropped
                {"seq": 99, "quote": "Haan"},  # no such segment: dropped
            ],
        ),
        "sentiment": label("positive"),
        "satisfaction": {"score": 72, "confidence": 0.6, "evidence": []},
        "engagement": label("medium"),
        "qualification": label("needs_review", 0.5),
        "next_action": label("follow_up"),
        "objections": [],
        "summary": {
            "short": "Wants a 2BHK near Gachibowli; asked for a call tomorrow evening.",
            "customer_requirements": ["2BHK", "Gachibowli"],
            "key_points": [],
            "next_steps": ["Call back tomorrow evening"],
            "call_back_at": "tomorrow evening",
        },
    }


async def ended_call(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    s: ApiSettings,
    segments: list[dict[str, Any]],
) -> tuple[Org, uuid.UUID]:
    org, call_id, _ = await live_call(vclient, factory, app_engine, s)
    if segments:
        r = await vclient.post(
            f"/internal/v1/calls/{call_id}/transcript-segments",
            json={"segments": segments},
            headers=svc(s, org.id, call_id),
        )
        assert r.status_code == 200, r.text
    async with create_sessionmaker(app_engine)() as session:
        await set_tenant(session, org_id=org.id)
        await apply_transition(session, call_id, "completed", source="provider")
        await session.commit()
    return org, call_id


async def analyse(
    app_engine: AsyncEngine, s: ApiSettings, org: Org, call_id: uuid.UUID, fake: FakeAnalyzer
) -> str:
    async with create_sessionmaker(app_engine)() as session:
        await set_tenant(session, org_id=org.id)
        what = await analyse_call(session, s, fake, call_id)
        await session.commit()
    return what


# ---------- pure parts ----------


def test_output_schema_and_pydantic_agree() -> None:
    CallAnalysisResult.model_validate(good_reply())
    assert set(OUTPUT_SCHEMA["required"]) == set(CallAnalysisResult.model_fields)
    # Structured outputs reject numeric constraints: the schema must not use them.
    assert "minimum" not in json.dumps(OUTPUT_SCHEMA)


def test_evidence_must_be_verbatim_and_point_at_a_real_segment() -> None:
    result = copy.deepcopy(good_reply())
    dropped = check_evidence(result, {int(str(t["seq"])): str(t["text"]) for t in TRANSCRIPT})
    assert dropped == 2
    assert result["buying_intent"]["evidence"] == [
        {"seq": 1, "quote": "I want a 2BHK near Gachibowli"}
    ]


@pytest.mark.parametrize(
    ("outcome", "next_action", "existing", "kinds"),
    [
        ("callback_requested", "no_action", set(), ["callback"]),
        ("interested", "send_information", set(), ["send_information"]),
        ("meeting_scheduled", "schedule_meeting", set(), ["book_slot"]),
        ("other", "transfer_to_human", set(), ["human_callback"]),
        ("callback_requested", "follow_up", {"book_slot"}, []),  # agent already booked
        ("not_interested", "no_action", set(), []),
    ],
)
def test_followup_rules(
    outcome: str, next_action: str, existing: set[str], kinds: list[str]
) -> None:
    row = CallAnalysis(outcome=outcome, next_action=next_action, result={}, summary="s")
    assert [t.kind for t in followups_for(row, existing)] == kinds


# ---------- the analysis ----------


async def test_ended_call_is_queued_analysed_and_corrected(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id = await ended_call(vclient, factory, app_engine, vsettings, TRANSCRIPT)
    # The state machine queued it in the same transaction.
    assert await count(engine, "SELECT count(*) FROM analysis_queue WHERE call_id = :c", c=call_id)
    claimed = await claim(
        create_sessionmaker(engine), vsettings, now=datetime.now(UTC) + timedelta(minutes=5)
    )
    assert (org.id, call_id, 1) in claimed

    fake = FakeAnalyzer(replies=[good_reply()])
    assert await analyse(app_engine, vsettings, org, call_id, fake) == "llm"
    assert fake.requests[0]["model"] == vsettings.analysis_model
    assert "[3] CALLER: Yes, call me tomorrow evening please." in fake.requests[0]["user"]

    a = (await vclient.get(f"{API}/calls/{call_id}/analysis", headers=org.h)).json()
    assert (a["status"], a["source"], a["prompt_version"]) == ("done", "llm", "call-analysis/v3")
    fields = {f["name"]: f for f in a["fields"]}
    assert fields["outcome"]["value"] == "callback_requested"
    assert fields["satisfaction_score"]["value"] == 72
    assert a["dropped_evidence"] == 2
    # Usage for the analysis tokens; follow-up from rule R1.
    assert (
        await count(
            engine,
            "SELECT count(*) FROM usage_records WHERE call_id = :c AND metric LIKE 'analysis_%'",
            c=call_id,
        )
        == 2
    )
    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert [f["kind"] for f in detail["followups"]] == ["callback"]
    assert detail["followups"][0]["details"].startswith("Asked to be called: tomorrow evening\n")

    # A viewer reads but can't correct; an agent can.
    viewer = await as_role(factory, org, Role.VIEWER)
    body = {"field": "buying_intent", "value": "high", "note": "asked about price twice"}
    url = f"{API}/calls/{call_id}/analysis/corrections"
    assert (await vclient.post(url, json=body, headers=viewer)).status_code == 403
    agent = await as_role(factory, org, Role.AGENT)
    r = await vclient.post(url, json=body, headers=agent)
    assert r.status_code == 201, r.text
    fields = {f["name"]: f for f in r.json()["fields"]}
    assert (fields["buying_intent"]["value"], fields["buying_intent"]["ai_value"]) == (
        "high",
        "medium",
    )
    assert fields["buying_intent"]["corrected"] is True
    bad = await vclient.post(url, json={"field": "sentiment", "value": "ecstatic"}, headers=agent)
    assert (bad.status_code, bad.json()["error"]["code"]) == (422, "invalid_correction")

    # A re-run keeps the human correction on top of the new AI value.
    r = await vclient.post(f"{API}/calls/{call_id}/analysis/rerun", headers=org.h)
    assert r.status_code == 202, r.text
    second = good_reply()
    second["buying_intent"] = label("low")
    await analyse(app_engine, vsettings, org, call_id, FakeAnalyzer(replies=[second]))
    a = (await vclient.get(f"{API}/calls/{call_id}/analysis", headers=org.h)).json()
    fields = {f["name"]: f for f in a["fields"]}
    assert (fields["buying_intent"]["value"], fields["buying_intent"]["ai_value"]) == (
        "high",
        "low",
    )
    assert detail["followups"]  # no duplicate callback task on re-run
    again = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert [f["kind"] for f in again["followups"]] == ["callback"]

    # The labelled dataset (manager+), for the evaluation script.
    r = await vclient.get(f"{API}/analysis/dataset", headers=org.h)
    assert r.status_code == 200
    rows = [json.loads(line) for line in r.text.splitlines()]
    assert rows[0]["labels"] == {"buying_intent": "high"}
    assert rows[0]["ai"]["buying_intent"] == "low"
    assert (await vclient.get(f"{API}/analysis/dataset", headers=agent)).status_code == 403


async def test_a_call_without_its_text_keeps_the_analysis_it_has(
    vclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    """Old texts are deleted after some days: the model must not judge "[deleted: too old]"."""
    org, call_id = await ended_call(vclient, factory, app_engine, vsettings, TRANSCRIPT)
    await analyse(app_engine, vsettings, org, call_id, FakeAnalyzer(replies=[good_reply()]))
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE call_transcript_segments SET text = '[deleted: too old]'"))
    r = await vclient.post(f"{API}/calls/{call_id}/analysis/rerun", headers=org.h)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "transcript_deleted")
    a = (await vclient.get(f"{API}/calls/{call_id}/analysis", headers=org.h)).json()
    assert a["status"] == "done"


async def test_correcting_to_callback_requested_adds_the_followup_once(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id = await ended_call(vclient, factory, app_engine, vsettings, TRANSCRIPT)
    reply = good_reply()
    reply["outcome"], reply["next_action"] = label("interested"), label("send_information")
    await analyse(app_engine, vsettings, org, call_id, FakeAnalyzer(replies=[reply]))

    async def kinds() -> list[str]:
        r = await vclient.get(f"{API}/calls/{call_id}", headers=org.h)
        return sorted(f["kind"] for f in r.json()["followups"])

    assert await kinds() == ["send_information"]
    url = f"{API}/calls/{call_id}/analysis/corrections"
    for value in ("callback_requested", "interested", "callback_requested"):
        r = await vclient.post(url, json={"field": "outcome", "value": value}, headers=org.h)
        assert r.status_code == 201, r.text
    assert await kinds() == ["callback", "send_information"]


async def test_invalid_reply_is_retried_once_with_the_errors(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id = await ended_call(vclient, factory, app_engine, vsettings, TRANSCRIPT)
    broken = good_reply()
    broken["satisfaction"]["score"] = 250
    fake = FakeAnalyzer(replies=[broken, good_reply()])
    assert await analyse(app_engine, vsettings, org, call_id, fake) == "llm"
    assert "satisfaction.score" in (fake.requests[1]["correction"] or "")

    fake = FakeAnalyzer(replies=[broken, broken])
    with pytest.raises(AnalysisError):
        await analyse(app_engine, vsettings, org, call_id, fake)


async def test_org_can_choose_a_cheaper_analysis_model(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id = await ended_call(vclient, factory, app_engine, vsettings, TRANSCRIPT)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE organizations SET settings = settings || "
                '\'{"analysis_model": "claude-haiku-5-5"}\'::jsonb WHERE id = :o'
            ),
            {"o": org.id},
        )
    fake = FakeAnalyzer(replies=[good_reply()])
    await analyse(app_engine, vsettings, org, call_id, fake)
    assert fake.requests[0]["model"] == "claude-haiku-5-5"


async def test_no_conversation_needs_no_model(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    # Answered, but the person never spoke: decided by rule.
    org, call_id = await ended_call(vclient, factory, app_engine, vsettings, [TRANSCRIPT[0]])
    fake = FakeAnalyzer()
    assert await analyse(app_engine, vsettings, org, call_id, fake) == "rules"
    a = (await vclient.get(f"{API}/calls/{call_id}/analysis", headers=org.h)).json()
    assert {f["name"]: f["value"] for f in a["fields"]}["outcome"] == "no_speech"
    # No answer: a telephony fact.
    async with engine.begin() as conn:
        await conn.execute(update(Call).where(Call.id == call_id).values(status="no_answer"))
    assert await analyse(app_engine, vsettings, org, call_id, fake) == "telephony"
    assert fake.requests == []
    a = (await vclient.get(f"{API}/calls/{call_id}/analysis", headers=org.h)).json()
    fields = {f["name"]: f for f in a["fields"]}
    assert (a["source"], fields["outcome"]["value"], fields["outcome"]["confidence"]) == (
        "telephony",
        "no_answer",
        1.0,
    )


async def test_erasure_blanks_the_analysis_text(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id = await ended_call(vclient, factory, app_engine, vsettings, TRANSCRIPT)
    await analyse(app_engine, vsettings, org, call_id, FakeAnalyzer(replies=[good_reply()]))
    url = f"{API}/calls/{call_id}/analysis/corrections"
    r = await vclient.post(
        url, json={"field": "summary", "value": "Ravi wants a flat", "note": "Ravi"}, headers=org.h
    )
    assert r.status_code == 201, r.text
    contact_id = (await vclient.get(f"{API}/contacts", headers=org.h)).json()["items"][0]["id"]
    r = await vclient.post(f"{API}/contacts/{contact_id}/erase", headers=org.h)
    assert r.status_code in (200, 204), r.text
    a = (await vclient.get(f"{API}/calls/{call_id}/analysis", headers=org.h)).json()
    fields = {f["name"]: f for f in a["fields"]}
    assert fields["summary"]["value"] == "[erased]"
    assert a["summary"] == {}
    assert [(c["corrected_value"], c["note"]) for c in a["corrections"]] == [("[erased]", "")]
    assert fields["outcome"]["value"] == "callback_requested"  # labels stay for analytics
