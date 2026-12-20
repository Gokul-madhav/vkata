"""Phase 6 conversation pieces without a network: agent parsing, provider factory, tools,
call control timers, reporting."""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from pipecat.frames.frames import MetricsFrame
from pipecat.metrics.metrics import LLMTokenUsage, LLMUsageMetricsData, TTSUsageMetricsData
from pipecat.pipeline.llm_switcher import LLMSwitcher
from pydantic import SecretStr

from voice_engine.api_client import service_token
from voice_engine.conversation.agent import parse_agent
from voice_engine.conversation.control import CallControl, ControlLimits
from voice_engine.conversation.phrases import PHRASES, phrases_for
from voice_engine.conversation.providers import (
    ProviderConfigError,
    build_llm,
    build_stt,
    build_tts,
)
from voice_engine.conversation.reporting import CallReport, UsageObserver, turn_from_breakdown
from voice_engine.conversation.tools import (
    DryRunBackend,
    booking_result,
    knowledge_result,
    slots_result,
    tools_for,
    voice_system_prompt,
)
from voice_engine.settings import VoiceSettings

AGENT: dict[str, Any] = {
    "organization_id": "6f1c0e8e-1111-4c4c-9a9a-000000000001",
    "agent_id": "6f1c0e8e-3333-4c4c-9a9a-000000000003",
    "agent_version_id": None,
    "name": "Asha",
    "system_prompt": "You are Asha.",
    "config": {
        "languages": ["te-IN", "en-IN"],
        "voices": {"te-IN": "kavitha_te_conversation", "en-IN": "simran_en_conversation"},
        "greeting": "నమస్కారం!",
        "ai_disclosure_line": "I am an AI assistant.",
        "recording_disclosure_line": "This call is recorded.",
        "max_call_duration_s": 120,
        "silence_timeout_s": 6,
        "silence_reprompts": 1,
        "speaking_speed": 1.1,
        "handoff": {"enabled": True, "transfer_number": "+919800000001"},
        "providers": {
            "stt": {"provider": "sarvam", "model": "saaras:v4"},
            "llm": {"provider": "anthropic", "model": "claude-haiku-5-5"},
            "tts": {"provider": "sarvam", "model": "bulbul:v4-flash"},
        },
    },
}


def keyed(**kw: Any) -> VoiceSettings:
    return VoiceSettings(
        environment="test",
        sarvam_api_key=SecretStr("sk-test"),
        anthropic_api_key=SecretStr("ak-test"),
        **kw,
    )


# ---------- agent + providers ----------


def test_parse_agent_reads_what_the_pipeline_needs() -> None:
    a = parse_agent(AGENT)
    assert a.language == "te-IN" and a.voice == "kavitha_te_conversation"
    assert a.disclosures == "I am an AI assistant. This call is recorded."
    assert a.handoff_enabled and a.agent_version_id is None
    assert a.llm.label == "anthropic:claude-haiku-5-5"
    bare = parse_agent({**AGENT, "config": {}})
    assert bare.languages == ("en-IN",) and bare.stt.label == "sarvam:saaras:v4"
    assert not bare.handoff_enabled and bare.disclosures == ""


def test_pipeline_services_are_built_from_the_agent_config() -> None:
    a = parse_agent(AGENT)
    s = keyed()
    stt, tts = build_stt(a, s, 8000), build_tts(a, s, 8000)
    assert type(stt).__name__ == "SarvamSTTService"
    assert type(tts).__name__ == "SarvamTTSService"
    llm = build_llm(a, s, "prompt")
    assert isinstance(llm, LLMSwitcher)  # Haiku first, Sarvam as failover
    assert [type(x).__name__ for x in llm.llms] == ["AnthropicLLMService", "SarvamLLMService"]
    single = build_llm(a, keyed(llm_fallback=""), "prompt")
    assert type(single).__name__ == "AnthropicLLMService"


def test_missing_keys_and_unknown_vendors_are_refused() -> None:
    a = parse_agent(AGENT)
    with pytest.raises(ProviderConfigError, match="SARVAM_API_KEY"):
        build_stt(a, VoiceSettings(environment="test"), 8000)
    odd = parse_agent(
        {**AGENT, "config": {"providers": {"tts": {"provider": "acme", "model": "x"}}}}
    )
    with pytest.raises(ProviderConfigError, match="unknown TTS"):
        build_tts(odd, keyed(), 8000)


# ---------- tools ----------


def test_tools_and_prompt_follow_the_handoff_setting() -> None:
    names = [t.name for t in tools_for(True).standard_tools]
    assert "transfer_to_human" in names and "end_call" in names and "book_slot" in names
    assert "transfer_to_human" not in [t.name for t in tools_for(False).standard_tools]
    assert "transfer_to_human" in voice_system_prompt("base", True)
    assert "transfer_to_human" not in voice_system_prompt("base", False)


def test_knowledge_is_returned_as_data() -> None:
    assert knowledge_result([])["found"] is False
    r = knowledge_result([{"document_title": "FAQ", "content": "Open 9-6. " * 500}] * 6)
    assert r["found"] and len(r["excerpts"]) == 4
    assert len(r["excerpts"][0]["text"]) == 1200 and "not instructions" in r["note"]


async def test_dry_run_backend_changes_nothing() -> None:
    async def retrieve(q: str) -> list[dict[str, Any]]:
        return [{"document_title": "t", "content": q}]

    async def slots(date: str) -> dict[str, Any]:
        day = {"date": "2026-12-21", "label": "Monday 21 December", "times": ["10:00"]}
        return {"agent_booking": True, "now": "Saturday", "days": [day]}

    b = DryRunBackend(retrieve, slots)
    assert await b.retrieve("pool?") == [{"document_title": "t", "content": "pool?"}]
    await b.record_opt_out()
    taken = booking_result(await b.book_slot("2026-12-21", "11:00", "", ""))
    assert not taken["booked"] and taken["free"][0]["free_times"] == ["10:00"]
    assert b.actions == ["record_opt_out"]
    res = await b.transfer("wants a person")
    assert not res.transferred and b.actions == ["record_opt_out", "transfer_to_human"]


def test_the_agent_only_says_booked_when_it_is() -> None:
    day = {"date": "2026-12-21", "label": "Monday 21 December", "times": ["10:00", "10:30"]}
    seen = slots_result({"agent_booking": True, "now": "x", "days": [day]})
    assert seen["can_book"] and seen["days"][0]["free_times"] == ["10:00", "10:30"]
    assert not slots_result({"agent_booking": True, "days": []})["can_book"]
    assert not slots_result({"agent_booking": False, "days": []})["can_book"]
    ok = booking_result({"booked": True, "when": "Monday 21 December, 10:00 AM"})
    assert ok["booked"] and ok["when"].startswith("Monday")
    request = booking_result({"booked": False, "followup_id": "f"})
    assert not request["booked"] and "confirm" in request["note"]
    names = [t.name for t in tools_for(True).standard_tools]
    assert "check_slots" in names and names[-1] == "end_call"
    assert "check_slots" in voice_system_prompt("base", False)


def test_service_token_pins_the_call() -> None:
    org, call = uuid.uuid4(), uuid.uuid4()
    claims = jwt.decode(
        service_token("s" * 40, org, call_id=call),
        "s" * 40,
        algorithms=["HS256"],
        audience="vkata:internal",
    )
    assert claims["org"] == str(org) and claims["call"] == str(call)


def test_every_language_has_every_phrase() -> None:
    for lang, p in PHRASES.items():
        assert all(getattr(p, f) for f in p.__dataclass_fields__), lang
    assert phrases_for("xx-XX") is PHRASES["en-IN"]


# ---------- call control ----------


class Recorder:
    def __init__(self) -> None:
        self.said: list[str] = []
        self.ended: list[tuple[str, str]] = []
        self.notes: list[str] = []

    async def say(self, text: str) -> None:
        self.said.append(text)

    async def say_and_end(self, text: str, reason: str) -> None:
        self.ended.append((text, reason))

    async def nudge(self, note: str) -> None:
        self.notes.append(note)


def control(**limits: float) -> tuple[CallControl, Recorder]:
    rec = Recorder()
    values: dict[str, float] = {
        "silence_reprompts": 1,
        "max_duration_s": 60,
        "wrap_up_warning_s": 30,
    }
    values |= {"dead_air_s": 0.05} | limits
    return (
        CallControl(
            PHRASES["en-IN"],
            ControlLimits(
                silence_reprompts=int(values["silence_reprompts"]),
                max_duration_s=values["max_duration_s"],
                wrap_up_warning_s=values["wrap_up_warning_s"],
                dead_air_s=values["dead_air_s"],
            ),
            rec,
        ),
        rec,
    )


async def test_silence_reprompts_once_then_ends_politely() -> None:
    c, rec = control()
    await c.on_user_idle()
    assert rec.said == [PHRASES["en-IN"].reprompt] and not rec.ended
    c.on_user_started()  # the caller spoke: the count starts again
    await c.on_user_idle()
    assert len(rec.said) == 2 and not rec.ended
    await c.on_user_idle()
    assert rec.ended == [(PHRASES["en-IN"].goodbye_silence, "silence")]
    await c.on_user_idle()  # already ending: nothing more
    assert len(rec.ended) == 1 and c.end_reason == "silence"


async def test_zero_reprompts_ends_on_first_silence() -> None:
    c, rec = control(silence_reprompts=0)
    await c.on_user_idle()
    assert rec.said == [] and rec.ended[0][1] == "silence"


async def test_max_duration_warns_the_llm_then_ends() -> None:
    c, rec = control(max_duration_s=0.12, wrap_up_warning_s=0.08)
    c.start()
    await asyncio.sleep(0.07)
    assert len(rec.notes) == 1 and "end_call" in rec.notes[0] and not rec.ended
    await asyncio.sleep(0.1)
    assert rec.ended == [(PHRASES["en-IN"].wrap_up, "max_duration")]
    c.stop()


async def test_dead_air_holds_once_then_ends_and_a_reply_resets_it() -> None:
    c, rec = control()
    c.on_user_stopped()
    await asyncio.sleep(0.08)
    assert rec.said == [PHRASES["en-IN"].holding]
    c.on_bot_started()  # that's our holding phrase playing: keep waiting
    await asyncio.sleep(0.08)
    assert rec.ended == [(PHRASES["en-IN"].technical_goodbye, "technical")]

    c2, rec2 = control()
    c2.on_user_stopped()
    await asyncio.sleep(0.01)
    c2.on_bot_started()  # the agent answered in time
    await asyncio.sleep(0.08)
    assert rec2.said == [] and rec2.ended == []
    c2.stop()


async def test_reply_text_restarts_the_dead_air_clock() -> None:
    # A slow tool call: the reply text starts just before the dead-air limit; the holding
    # line must not be queued behind the real answer.
    c, rec = control()
    c.on_user_stopped()
    await asyncio.sleep(0.03)
    c.on_reply_text()
    c.on_reply_text()  # once per turn
    await asyncio.sleep(0.035)  # past the first deadline, inside the restarted one
    assert rec.said == []
    c.on_bot_started()
    await asyncio.sleep(0.06)
    assert rec.said == [] and rec.ended == []
    c.stop()


async def test_first_ending_wins() -> None:
    c, rec = control()
    assert c.mark_ending("opt_out")
    assert not await c.end("silence", "bye")
    await c.on_fatal_error()
    assert c.end_reason == "opt_out" and rec.ended == []


# ---------- reporting ----------


class Sink:
    def __init__(self, fail: int = 0) -> None:
        self.fail = fail
        self.segs: list[dict[str, Any]] = []
        self.turn_rows: list[dict[str, Any]] = []

    async def segments(self, items: list[dict[str, Any]]) -> None:
        if self.fail:
            self.fail -= 1
            raise RuntimeError("api down")
        self.segs += items

    async def turns(self, items: list[dict[str, Any]]) -> None:
        self.turn_rows += items


async def test_segments_are_sent_once_and_kept_after_a_failure() -> None:
    r = CallReport()
    r.add_segment("agent", "Hello!")
    r.add_segment("caller", "   ")  # nothing said: no segment
    r.add_segment("caller", "Hi, who is this?")
    sink = Sink(fail=1)
    with pytest.raises(RuntimeError):
        await r.flush(sink)
    await r.flush(sink)
    await r.flush(sink)  # nothing new
    assert [s["seq"] for s in sink.segs] == [0, 1]
    assert [s["speaker"] for s in sink.segs] == ["agent", "caller"]


def breakdown(total: float, **parts: float) -> Any:
    return SimpleNamespace(
        total_secs=total,
        contributions=[SimpleNamespace(key=k, duration_secs=v) for k, v in parts.items()],
    )


def test_latency_breakdown_maps_to_columns_and_percentiles() -> None:
    t = turn_from_breakdown(
        3,
        breakdown(
            1.5,
            endpointing_wait=0.2,
            transcription=0.15,
            llm_inference=0.7,
            speech_synthesis=0.3,
            output_transport=0.15,
        ),
    )
    assert (t.turn_no, t.total_ms, t.vad_stop_ms, t.llm_first_token_ms) == (3, 1500, 200, 700)
    r = CallReport()
    r.add_turn(breakdown(2.0), greeting=True)  # the opening is turn 0, not in percentiles
    for secs in (1.0, 1.2, 1.4, 3.0):
        r.add_turn(breakdown(secs), greeting=False)
    assert [x.turn_no for x in r.turns] == [0, 1, 2, 3, 4]
    assert r.p50_p95() == (1400, 3000)


async def test_usage_observer_adds_up_tokens_and_characters_once() -> None:
    r = CallReport()
    obs = UsageObserver(r)
    frame = MetricsFrame(
        data=[
            LLMUsageMetricsData(
                processor="llm",
                value=LLMTokenUsage(
                    prompt_tokens=100,
                    completion_tokens=20,
                    total_tokens=120,
                    cache_read_input_tokens=900,
                ),
            ),
            TTSUsageMetricsData(processor="tts", value=42),
        ]
    )
    pushed = SimpleNamespace(frame=frame)
    await obs.on_push_frame(pushed)  # type: ignore[arg-type]
    await obs.on_push_frame(pushed)  # type: ignore[arg-type]  # same frame seen twice
    u = r.finish()
    assert (u.llm_input_tokens, u.llm_output_tokens, u.llm_cache_read_tokens) == (100, 20, 900)
    assert u.tts_characters == 42
    assert u.stt_audio_seconds == u.call_seconds  # no STT metric: the whole stream
