"""A restart in the middle of a conversation: the whole pipeline with pretend vendors (no network),
through the real /ws/plivo door and the drain that SIGTERM starts."""

from __future__ import annotations

import base64
import functools
import json
import time
from collections.abc import AsyncGenerator, Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipecat.frames.frames import Frame, LLMContextFrame, TranscriptionFrame, TTSAudioRawFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.llm_service import LLMService
from pipecat.services.settings import LLMSettings, TTSSettings
from pipecat.services.tts_service import TTSService
from starlette.websockets import WebSocketDisconnect

from voice_engine.api_client import InternalApiClient
from voice_engine.conversation import session as conversation
from voice_engine.conversation.phrases import phrases_for
from voice_engine.main import WS_NOT_READY, create_app
from voice_engine.sessions.registry import drain
from voice_engine.settings import VoiceSettings
from voice_engine.tests.test_voice_engine import AGENT, CALL_ID, ORG_ID, START

SAID = "Is the flat still free?"


class FakeSTT(FrameProcessor):
    """Hears what the test says the caller said."""

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        await self.push_frame(frame, direction)

    async def hear(self, text: str) -> None:
        await self.push_frame(TranscriptionFrame(text=text, user_id="caller", timestamp=""))


class FakeTTS(TTSService):
    """Speaks a tenth of a second of silence for any text."""

    def __init__(self, spoken: list[str], sample_rate: int) -> None:
        super().__init__(
            sample_rate=sample_rate,
            push_start_frame=True,
            push_stop_frames=True,
            stop_frame_timeout_s=0.1,
            settings=TTSSettings(model="fake", voice="fake", language=None),
        )
        self.spoken = spoken

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        self.spoken.append(text)
        rate = self.sample_rate
        yield TTSAudioRawFrame(bytes(rate // 5), rate, 1, context_id=context_id)


class QuietLLM(LLMService):
    """Still thinking when the restart comes: never answers."""

    def __init__(self) -> None:
        super().__init__(settings=LLMSettings(model="fake"))

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if not isinstance(frame, LLMContextFrame):
            await self.push_frame(frame, direction)


def _until(what: str, done: Callable[[], bool], limit_s: float = 15.0) -> None:
    end = time.monotonic() + limit_s
    while not done():
        assert time.monotonic() < end, f"waited too long: {what}"
        time.sleep(0.02)


def test_restart_in_a_conversation_says_goodbye_and_reports_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posted: list[tuple[str, dict[str, Any]]] = []
    spoken: list[str] = []
    ears = FakeSTT()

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
    monkeypatch.setattr(conversation, "build_llm", lambda *_: QuietLLM())
    monkeypatch.setattr(
        conversation, "build_tts", lambda _a, _s, rate, **_kw: FakeTTS(spoken, rate)
    )
    settings = VoiceSettings(environment="test", dead_air_s=20, flush_interval_s=0.5)
    app = create_app(settings)
    goodbye = phrases_for("en-IN").shutdown_goodbye

    def lines() -> list[tuple[str, str]]:
        return [
            (s["speaker"], s["text"])
            for kind, body in posted
            if kind == "transcript-segments"
            for s in body["segments"]
        ]

    # One event loop for the socket and the drain, as in the real program.
    with TestClient(app) as client:
        assert client.portal is not None
        with client.websocket_connect("/ws/plivo") as ws:
            ws.send_text(json.dumps(START))
            _until("the greeting", lambda: ("agent", "Hi!") in lines())
            client.portal.call(ears.hear, SAID)
            _until("the caller's words", lambda: ("caller", SAID) in lines())
            assert not [1 for kind, _ in posted if kind == "completed"]

            started = time.monotonic()
            ended = client.portal.call(
                functools.partial(
                    drain,
                    app.state.registry,
                    timeout_s=0.1,
                    force_end=app.state.force_end,
                    poll_s=0.02,
                )
            )
            assert ended is True
            assert time.monotonic() - started < 10  # the container gets 30 s for this
            audio = 0
            with pytest.raises(WebSocketDisconnect):  # closing the stream hangs up the phone
                while True:
                    message = json.loads(ws.receive_text())
                    if message.get("event") == "playAudio":
                        audio += len(base64.b64decode(message["media"]["payload"]))
        assert client.get("/ready").status_code == 503
        with (  # no new calls while it stops
            pytest.raises(WebSocketDisconnect) as refused,
            client.websocket_connect("/ws/plivo"),
        ):
            pass
        assert refused.value.code == WS_NOT_READY

    assert spoken == ["Hi!", goodbye]
    assert audio >= 2 * 700  # both really went out on the line (100 ms each, 8 kHz mu-law)
    reports = [body for kind, body in posted if kind == "completed"]
    assert [r["end_reason"] for r in reports] == ["shutdown"]
    assert reports[0]["usage"]["call_seconds"] > 0
    # The transcript so far, each line once, before the final report.
    assert lines() == [("agent", "Hi!"), ("caller", SAID), ("agent", goodbye)]
    assert posted[-1][0] == "completed"
