"""Whole calls through the real pipeline with pretend vendors (no network): what the caller
hears when Claude hangs, and when the agent ends the call."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator, Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipecat.frames.frames import (
    Frame,
    FunctionCallFromLLM,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.llm_service import LLMService
from pipecat.services.settings import LLMSettings
from starlette.websockets import WebSocketDisconnect

from voice_engine.api_client import InternalApiClient
from voice_engine.conversation import session as conversation
from voice_engine.conversation.phrases import phrases_for
from voice_engine.main import create_app
from voice_engine.settings import VoiceSettings
from voice_engine.tests.test_shutdown import FakeSTT, FakeTTS, _until
from voice_engine.tests.test_voice_engine import AGENT, CALL_ID, ORG_ID, START

Turn = Callable[["ScriptedLLM", Any], AsyncGenerator[None, None]]


class ScriptedLLM(LLMService):
    """Answers each request with the next step; works inside process_frame, as Claude's does."""

    def __init__(self, steps: list[Any]) -> None:
        super().__init__(settings=LLMSettings(model="fake"))
        self.steps, self.asked = steps, 0

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if not isinstance(frame, LLMContextFrame):
            await self.push_frame(frame, direction)
            return
        self.asked += 1
        step = self.steps.pop(0) if self.steps else "Extra reply."
        if step == "hang":
            await asyncio.sleep(60)
            return
        text, tool = step if isinstance(step, tuple) else (step, None)
        if text == "slow":
            await asyncio.sleep(1.5)
            text = "Yes, it is."
        await self.push_frame(LLMFullResponseStartFrame())
        if text:
            await self.push_frame(LLMTextFrame(text))
        if tool:
            await self.run_function_calls(
                [FunctionCallFromLLM(tool[0], f"t{self.asked}", tool[1], frame.context)]
            )
        await self.push_frame(LLMFullResponseEndFrame())


def _call(
    monkeypatch: pytest.MonkeyPatch, steps: list[Any], said: list[str], **settings: Any
) -> tuple[list[str], str, ScriptedLLM]:
    """One call: the greeting, then the caller's lines. What was spoken, and how it ended."""
    posted: list[tuple[str, Any]] = []
    spoken: list[str] = []
    holding = phrases_for("en-IN").holding
    ears, llm = FakeSTT(), ScriptedLLM(steps)

    async def open_session(self: Any, token: str, **kw: Any) -> dict[str, Any]:
        return {
            "call_id": CALL_ID,
            "organization_id": ORG_ID,
            "agent": AGENT,
            "disclosures_spoken_by_provider": True,
        }

    async def call(self: Any, method: str, path: str, org: Any, body: Any = None, **kw: Any) -> Any:
        posted.append((path.rsplit("/", 1)[1], body))
        return {}

    monkeypatch.setattr(InternalApiClient, "open_voice_session", open_session)
    monkeypatch.setattr(InternalApiClient, "_call", call)
    monkeypatch.setattr(conversation, "build_stt", lambda *_: ears)
    monkeypatch.setattr(conversation, "build_llm", lambda *_: llm)
    monkeypatch.setattr(
        conversation, "build_tts", lambda _a, _s, rate, **_kw: FakeTTS(spoken, rate)
    )
    # Without the early reply every request is a real one, so the steps can be counted.
    plain = VoiceSettings(
        environment="test", flush_interval_s=0.5, early_reply_enabled=False, **settings
    )
    app = create_app(plain)
    with TestClient(app) as client, client.websocket_connect("/ws/plivo") as ws:
        assert client.portal is not None
        ws.send_text(json.dumps(START))
        for line in said:
            _until("the agent's words", lambda: bool(spoken) and spoken[-1] != holding)
            client.portal.call(asyncio.sleep, 0.5)
            heard = len(spoken)
            client.portal.call(ears.hear, line)
            if line is not said[-1]:
                _until("an answer", lambda n=heard: len(spoken) > n)  # type: ignore[misc]
        with pytest.raises(WebSocketDisconnect):
            while True:
                ws.receive_text()
        # The line is closed before the final report is out; leaving now would cancel it.
        _until("the end of the session", lambda: app.state.registry.active == 0)
    ends = [body["end_reason"] for kind, body in posted if kind == "completed"]
    assert len(ends) == 1
    return spoken, ends[0], llm


def test_when_claude_hangs_the_caller_hears_it_and_the_call_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = time.monotonic()
    spoken, end, _ = _call(monkeypatch, ["hang", "hang", "hang"], ["Is it free?"], dead_air_s=1)
    phrases = phrases_for("en-IN")
    assert spoken == ["Hi!", phrases.holding, phrases.technical_goodbye]
    assert end == "technical"
    assert time.monotonic() - started < 20  # not when Claude finally gives up


def test_the_goodbye_is_said_once(monkeypatch: pytest.MonkeyPatch) -> None:
    bye = ("Thank you, goodbye!", ("end_call", {"reason": "completed"}))
    spoken, end, llm = _call(monkeypatch, [bye, bye, bye], ["No, that is all."])
    assert spoken == ["Hi!", "Thank you, goodbye!"]
    assert end == "completed"
    assert llm.asked == 1


def test_a_silent_hang_up_still_gets_a_goodbye(monkeypatch: pytest.MonkeyPatch) -> None:
    steps = [("", ("end_call", {"reason": "completed"})), "Goodbye!"]
    spoken, end, _ = _call(monkeypatch, steps, ["No, that is all."])
    assert spoken == ["Hi!", "Goodbye!"]
    assert end == "completed"


def test_a_slow_answer_comes_after_the_holding_line(monkeypatch: pytest.MonkeyPatch) -> None:
    steps = [("slow", None), ("Bye!", ("end_call", {"reason": "completed"}))]
    spoken, _, _ = _call(monkeypatch, steps, ["Is it free?", "Okay."], dead_air_s=1)
    assert spoken == ["Hi!", phrases_for("en-IN").holding, "Yes, it is.", "Bye!"]
