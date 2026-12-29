"""Streaming speech delivery (voice_engine/delivery): aggregation, audio guard, timing, wiring."""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    TTSStoppedFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import FramePushed
from pipecat.pipeline.pipeline import Pipeline
from pipecat.processors.frame_processor import FrameDirection
from pipecat.serializers.plivo import PlivoFrameSerializer
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.tests.utils import SleepFrame, run_test
from pydantic import SecretStr, ValidationError

from voice_engine.conversation.agent import parse_agent
from voice_engine.conversation.providers import _SarvamHttpTTS, build_tts
from voice_engine.delivery.aggregation import DeliveryTextAggregator
from voice_engine.delivery.audio_guard import AudioGuard
from voice_engine.delivery.timing import SpeechTimingObserver, percentile
from voice_engine.settings import VoiceSettings
from voice_engine.speech.prepare import SpeechConfig, SpeechPreparer
from voice_engine.speech.pronunciation import PronunciationDictionary

AGENT: dict[str, Any] = {
    "organization_id": "6f1c0e8e-1111-4c4c-9a9a-000000000001",
    "agent_id": "6f1c0e8e-3333-4c4c-9a9a-000000000003",
    "name": "Asha",
    "system_prompt": "You are Asha.",
    "config": {
        "languages": ["en-IN"],
        "voices": {"en-IN": "simran_en_conversation"},
        "providers": {"tts": {"provider": "sarvam", "model": "bulbul:v4-flash"}},
    },
}


def settings(**overrides: Any) -> VoiceSettings:
    return VoiceSettings(environment="test", sarvam_api_key=SecretStr("sk-test"), **overrides)


async def pieces(agg: DeliveryTextAggregator, tokens: list[str]) -> list[str]:
    out = [a.text for t in tokens async for a in agg.aggregate(t)]
    rest = await agg.flush()
    return out + ([rest.text] if rest and rest.text else [])


def words(text: str) -> list[str]:
    return text.split()


# ---------- aggregation ----------


async def test_sentence_mode_sends_whole_sentences_and_flushes_the_tail() -> None:
    agg = DeliveryTextAggregator()
    tokens = ["Hello Ravi", "! How are", " you today? I can", " help with that"]
    out = await pieces(agg, tokens)
    assert out == ["Hello Ravi!", "How are you today?", "I can help with that"]


async def test_tokens_split_inside_words_are_never_cut_there() -> None:
    agg = DeliveryTextAggregator(mode="phrase", min_chars=30, max_chars=50)
    text = "Our new project in Kokapet has two and three bedroom flats, ready by next March"
    tokens = [text[i : i + 3] for i in range(0, len(text), 3)]  # cuts inside words
    out = await pieces(agg, tokens)
    assert words(" ".join(out)) == words(text)  # nothing lost, split or reordered
    for piece in out:
        assert piece == piece.strip() and piece  # no empty or padded pieces
    assert all(len(p) <= 50 + len("bedroom") for p in out)


async def test_size_cap_cuts_long_sentences_at_a_word_boundary() -> None:
    agg = DeliveryTextAggregator(min_chars=30, max_chars=50)
    text = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen."
    out = await pieces(agg, [text])
    assert len(out) == 2
    assert words(" ".join(out)) == words(text)
    assert len(out[0]) >= 50 and out[0].split()[-1] in text.split()


async def test_phrase_mode_cuts_at_a_comma_only_once_long_enough() -> None:
    agg = DeliveryTextAggregator(mode="phrase", min_chars=30, max_chars=150)
    out = await pieces(agg, ["Yes, sure. Our Kokapet project has two bedroom flats, and parking."])
    assert out == ["Yes, sure.", "Our Kokapet project has two bedroom flats,", "and parking."]


async def test_first_phrase_mode_is_quick_once_per_reply() -> None:
    agg = DeliveryTextAggregator(mode="first_phrase", min_chars=30, max_chars=150)
    reply = "Our Kokapet project has two bedroom flats, and parking, and also a very big garden."
    cut = ["Our Kokapet project has two bedroom flats,", "and parking, and also a very big garden."]
    assert await pieces(agg, [reply]) == cut
    assert await pieces(agg, [reply]) == cut  # the next reply starts quickly again


async def test_sentence_mode_ignores_commas() -> None:
    agg = DeliveryTextAggregator(mode="sentence", min_chars=30, max_chars=150)
    out = await pieces(agg, ["Our Kokapet project has two bedroom flats, and parking."])
    assert out == ["Our Kokapet project has two bedroom flats, and parking."]


async def test_phrase_mode_sends_after_the_wait_at_a_word_boundary() -> None:
    now = [0.0]
    agg = DeliveryTextAggregator(
        mode="phrase", min_chars=30, max_chars=150, max_wait_ms=800, clock=lambda: now[0]
    )
    out = [a.text async for a in agg.aggregate("We have flats in Kokapet and Narsingi near")]
    assert out == []  # still inside the wait
    now[0] = 0.9
    out = [a.text async for a in agg.aggregate(" the")]  # " " arrives after the wait
    assert out == ["We have flats in Kokapet and Narsingi near"]
    rest = await agg.flush()
    assert rest is not None and rest.text == "the"


async def test_the_wait_never_sends_tiny_pieces() -> None:
    now = [0.0]
    agg = DeliveryTextAggregator(mode="phrase", min_chars=30, max_wait_ms=100, clock=lambda: now[0])
    _ = [a async for a in agg.aggregate("Okay")]
    now[0] = 5.0
    assert [a.text async for a in agg.aggregate(" so")] == []  # under min_chars


async def test_question_marks_and_hindi_danda_end_sentences() -> None:
    agg = DeliveryTextAggregator()
    out = await pieces(agg, ["Kya aap free hain? Main kal call karungi। Theek hai"])
    assert out[0] == "Kya aap free hain?"
    assert words(" ".join(out)) == words("Kya aap free hain? Main kal call karungi। Theek hai")


async def test_interruption_and_reset_drop_the_partial_buffer() -> None:
    agg = DeliveryTextAggregator(mode="phrase", max_wait_ms=10)
    _ = [a async for a in agg.aggregate("This half sentence was cut")]
    await agg.handle_interruption()
    assert await agg.flush() is None
    _ = [a async for a in agg.aggregate("Another")]
    await agg.reset()
    assert await agg.flush() is None


async def test_piece_hook_fires_once_per_piece() -> None:
    calls: list[int] = []
    agg = DeliveryTextAggregator(on_piece=lambda: calls.append(1))
    await pieces(agg, ["Hi there friend. How are you? Bye"])
    assert len(calls) == 3


# ---------- audio guard ----------


def audio(context: str, n: int = 320, *, interruptible: bool = True) -> TTSAudioRawFrame:
    frame = TTSAudioRawFrame(b"\x01\x00" * (n // 2), 8000, 1, context_id=context)
    frame.interruptible = interruptible
    return frame


async def guard_run(guard: AudioGuard, frames: list[Any]) -> list[Any]:
    """Frames that leave the guard (downstream), through Pipecat's own test runner. Each frame
    gets its own moment, as on a live call (system frames otherwise jump the queue)."""
    paced: list[Any] = [SleepFrame(sleep=0.2)]  # let the runner start
    for frame in frames:
        paced += [frame, SleepFrame(sleep=0.05)]
    down, _ = await run_test(guard, frames_to_send=paced)
    return list(down)


async def test_stale_audio_after_an_interruption_is_dropped() -> None:
    guard = AudioGuard()
    out = await guard_run(
        guard, [audio("r1"), InterruptionFrame(), audio("r1"), audio("r1"), audio("r2")]
    )
    sent = [f.context_id for f in out if isinstance(f, TTSAudioRawFrame)]
    assert sent == ["r1", "r2"]  # the old reply's late chunks never reach the line
    assert guard.stats.dropped_stale == 2


async def test_uninterruptible_speech_survives_an_interruption() -> None:
    guard = AudioGuard()
    frames = [audio("disc", interruptible=False), InterruptionFrame()]
    frames += [audio("disc", interruptible=False)]
    out = await guard_run(guard, frames)
    assert sum(isinstance(f, TTSAudioRawFrame) for f in out) == 2


async def test_invalid_frames_are_dropped_and_odd_bytes_carried() -> None:
    guard = AudioGuard()
    empty = TTSAudioRawFrame(b"", 8000, 1, context_id="r")
    stereo = TTSAudioRawFrame(b"\x00" * 8, 8000, 2, context_id="r")
    odd = TTSAudioRawFrame(b"\x01\x02\x03", 8000, 1, context_id="r")
    nxt = TTSAudioRawFrame(b"\x04\x05\x06", 8000, 1, context_id="r")
    out = await guard_run(guard, [empty, stereo, odd, nxt])
    sent = [f.audio for f in out if isinstance(f, TTSAudioRawFrame)]
    assert sent == [b"\x01\x02", b"\x03\x04\x05\x06"]  # sample alignment kept
    assert all(len(a) % 2 == 0 for a in sent)
    assert out[-1].num_frames == 2
    assert guard.stats.dropped_invalid == 2


async def test_reply_audio_is_bounded() -> None:
    guard = AudioGuard(max_reply_s=5.0)
    second = 8000 * 2
    out = await guard_run(guard, [audio("r", second) for _ in range(8)])
    assert sum(isinstance(f, TTSAudioRawFrame) for f in out) == 5
    assert guard.stats.dropped_over_limit == 3
    out = await guard_run(guard, [TTSStoppedFrame(context_id="r"), audio("r2", second)])
    assert isinstance(out[-1], TTSAudioRawFrame)  # a new reply starts from zero


async def test_order_and_bytes_are_preserved() -> None:
    guard = AudioGuard()
    frames = [TTSAudioRawFrame(bytes([i, i]), 8000, 1, context_id="r") for i in range(50)]
    out = await guard_run(guard, frames)
    assert [f.audio for f in out] == [bytes([i, i]) for i in range(50)]


async def test_concurrent_calls_never_share_audio_state() -> None:
    a, b = AudioGuard(), AudioGuard()
    out_a, out_b = await asyncio.gather(
        guard_run(a, [audio("x"), InterruptionFrame(), audio("x")]),
        guard_run(b, [audio("x"), audio("x")]),
    )
    assert sum(isinstance(f, TTSAudioRawFrame) for f in out_a) == 1
    assert sum(isinstance(f, TTSAudioRawFrame) for f in out_b) == 2  # b never saw a's barge-in


async def test_the_silence_before_a_reply_is_cut_and_the_words_are_not() -> None:
    guard = AudioGuard(trim_start=True)
    silent, sound = b"\x00\x00" * 800, b"\x00\x08" * 800  # 100 ms each
    frames = [silent, silent[:800] + sound, silent + sound]
    out = await guard_run(guard, [TTSAudioRawFrame(a, 8000, 1, context_id="r") for a in frames])
    sent = b"".join(f.audio for f in out if isinstance(f, TTSAudioRawFrame))
    # 20 ms of each silent start is kept; later pauses are untouched.
    assert sent == silent[:640] + sound + silent + sound
    assert guard.stats.trimmed_ms == 110


async def test_only_so_much_silence_is_cut() -> None:
    guard = AudioGuard(trim_start=True)
    frames = [TTSAudioRawFrame(b"\x00\x00" * 8000, 8000, 1, context_id="r")]
    out = await guard_run(guard, list(frames))
    assert sum(len(f.audio) for f in out if isinstance(f, TTSAudioRawFrame)) == 600 * 16


# ---------- timing ----------


def pushed(frame: Any, seconds: float, source: Any = None) -> FramePushed:
    return FramePushed(
        source=source,
        destination=cast(Any, None),
        frame=frame,
        direction=FrameDirection.DOWNSTREAM,
        timestamp=int(seconds * 1e9),
    )


async def test_timing_measures_each_stage_from_the_caller_stop() -> None:
    guard = AudioGuard()
    t = SpeechTimingObserver(audio_guard=guard)
    tts_audio = audio("r")
    for p in [
        pushed(VADUserStoppedSpeakingFrame(), 10.0),
        pushed(LLMTextFrame("Hi"), 10.4),
        pushed(TTSStartedFrame(context_id="r"), 10.45),
        pushed(tts_audio, 10.7),
        pushed(tts_audio, 10.71, source=guard),
        pushed(BotStartedSpeakingFrame(), 10.75),
        pushed(LLMTextFrame("late"), 10.8),  # only the first token counts
        pushed(BotStoppedSpeakingFrame(), 12.0),
    ]:
        await t.on_push_frame(p)
        if isinstance(p.frame, TTSStartedFrame):
            t.phrase_ready()
    s = t.summary()
    assert s["llm_first_token_p50_ms"] == 400
    assert s["first_phrase_p50_ms"] == 450
    assert s["tts_first_audio_p50_ms"] == 700
    assert s["first_audio_sent_p50_ms"] == 710
    assert s["first_audible_p50_ms"] == 750
    assert s["response_complete_p50_ms"] == 2000


async def test_timing_measures_barge_in() -> None:
    t = SpeechTimingObserver()
    for p in [
        pushed(VADUserStoppedSpeakingFrame(), 1.0),
        pushed(BotStartedSpeakingFrame(), 2.0),
        pushed(VADUserStartedSpeakingFrame(), 3.0),
        pushed(InterruptionFrame(), 3.05),
        pushed(BotStoppedSpeakingFrame(), 3.12),
    ]:
        await t.on_push_frame(p)
    s = t.summary()
    assert s["interrupt_detect_p50_ms"] == 50
    assert s["interrupt_stop_p50_ms"] == 120


def test_percentiles() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 95
    assert percentile(values, 99) == 99
    assert percentile([], 50) is None
    assert percentile([7.0], 99) == 7.0


# ---------- settings and wiring ----------


def test_defaults_keep_existing_agents_working() -> None:
    s = settings()
    assert s.tts_streaming_enabled and s.tts_barge_in_enabled
    assert s.tts_aggregation_mode == "first_phrase"
    assert (s.tts_min_chunk_size, s.tts_max_chunk_size) == (30, 150)


@pytest.mark.parametrize(
    "bad",
    [
        {"tts_min_chunk_size": 10},  # Sarvam's min_buffer_size is 30-200
        {"tts_max_chunk_size": 900},  # Sarvam's max_chunk_length is 50-500
        {"tts_aggregation_mode": "word"},
    ],
)
def test_out_of_range_settings_are_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        settings(**bad)


def test_streaming_tts_gets_sarvam_buffer_sizes_and_our_aggregator() -> None:
    tts = build_tts(parse_agent(AGENT), settings(tts_min_chunk_size=40), 8000)
    assert isinstance(tts, SarvamTTSService)
    sarvam = cast(Any, tts._settings)
    assert sarvam.min_buffer_size == 40
    assert sarvam.max_chunk_length == 150
    assert tts._append_trailing_space is True
    assert isinstance(tts._text_aggregator, DeliveryTextAggregator)


def test_streaming_off_uses_the_http_api() -> None:
    tts = build_tts(parse_agent(AGENT), settings(tts_streaming_enabled=False), 8000)
    assert isinstance(tts, _SarvamHttpTTS)
    assert isinstance(tts._text_aggregator, DeliveryTextAggregator)


def test_token_mode_keeps_pipecat_streaming_tokens() -> None:
    tts = build_tts(parse_agent(AGENT), settings(tts_aggregation_mode="token"), 8000)
    assert not isinstance(tts._text_aggregator, DeliveryTextAggregator)


# ---------- end to end: LLM -> aggregation -> preparation -> Sarvam -> guard -> Plivo ----------


def offline_tts(**overrides: Any) -> tuple[Any, list[str]]:
    """The real SarvamTTSService from build_tts with the speech preparer, its websocket replaced
    by a recorder that answers each text with audio, as Sarvam's receive loop does."""
    preparer = SpeechPreparer(SpeechConfig(), PronunciationDictionary.builtin())
    tts = build_tts(
        parse_agent(AGENT),
        settings(**overrides),
        8000,
        text_transforms=[("*", preparer.tts_transform)],
    )
    sent: list[str] = []

    async def send_text(text: str) -> None:
        sent.append(text)
        context_id = tts.get_active_audio_context_id()
        if context_id and tts.audio_context_available(context_id):
            n = len(sent)
            frame = TTSAudioRawFrame(bytes([n, 0]) * 160, 8000, 1, context_id=context_id)
            await tts.append_to_audio_context(context_id, frame)

    tts._connect = AsyncMock()
    tts._disconnect = AsyncMock()
    tts._send_text = send_text
    return tts, sent


async def test_full_flow_to_plivo_messages_in_order() -> None:
    tts, sent = offline_tts()
    guard = AudioGuard()
    down, _ = await run_test(
        Pipeline([tts, guard]),
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame(text="Hello Ravi! Your visit is"),
            LLMTextFrame(text=" on 12 March at 10:30 AM. Shall I"),
            LLMTextFrame(text=" confirm it?"),
            LLMFullResponseEndFrame(),
        ],
    )
    # Sentences reach Sarvam as they complete, prepared, each with a trailing space.
    assert sent == [
        "Hello Ravi! ",
        "Your visit is on twelfth March at ten thirty AM. ",
        "Shall I confirm it? ",
    ]
    chunks = [f for f in down if isinstance(f, TTSAudioRawFrame)]
    assert [c.audio[0] for c in chunks] == [1, 2, 3]  # one chunk per sentence, in order

    plivo = PlivoFrameSerializer(
        stream_id="s1",
        params=PlivoFrameSerializer.InputParams(
            audio_in_sample_rate=8000, audio_out_sample_rate=8000, auto_hang_up=False
        ),
    )
    for chunk in chunks:
        msg = json.loads(str(await plivo.serialize(chunk)))
        assert msg["event"] == "playAudio" and msg["streamId"] == "s1"
        assert msg["media"]["contentType"] == "audio/x-mulaw"
        assert msg["media"]["sampleRate"] == 8000
        # 8 kHz PCM16 in, 8 kHz mu-law out: one byte per sample, no resampling.
        assert len(base64.b64decode(msg["media"]["payload"])) == len(chunk.audio) // 2
    assert json.loads(str(await plivo.serialize(InterruptionFrame())))["event"] == "clearAudio"


async def test_full_flow_barge_in_leaves_no_stale_audio() -> None:
    tts, sent = offline_tts()
    guard = AudioGuard()
    down, _ = await run_test(
        Pipeline([tts, guard]),
        frames_to_send=[
            SleepFrame(sleep=0.2),
            LLMFullResponseStartFrame(),
            LLMTextFrame(text="This first answer is long. It keeps going"),
            SleepFrame(sleep=0.2),
            InterruptionFrame(),  # the caller talks over the agent
            SleepFrame(sleep=0.1),
            LLMFullResponseEndFrame(),
        ],
    )
    assert sent == ["This first answer is long. "]
    # The half-sentence that was still buffering is dropped, not spoken after the barge-in.
    assert "It keeps going" not in " ".join(sent)
    after = down[next(i for i, f in enumerate(down) if isinstance(f, InterruptionFrame)) :]
    assert not any(isinstance(f, TTSAudioRawFrame) for f in after)
    assert guard.stats.interruptions == 1


async def test_tts_send_failure_reports_an_error_without_hanging() -> None:
    tts, _ = offline_tts()

    async def broken(_text: str) -> None:
        raise ConnectionError("socket closed")

    tts._send_text = broken
    down, up = await run_test(
        tts,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame(text="Hello there."),
            LLMFullResponseEndFrame(),
        ],
    )
    names = [type(f).__name__ for f in [*down, *up]]
    assert "ErrorFrame" in names
    tts._connect.assert_awaited()  # it reconnects for the next reply


async def test_a_number_is_never_cut_off_from_the_word_it_counts() -> None:
    # "3" alone would be read "three", then "గంటలకు": they must reach the voice together.
    agg = DeliveryTextAggregator(mode="phrase", min_chars=5, max_wait_ms=1, clock=_ticking())
    out = await pieces(agg, ["రేపు బుధవారం మధ్యాహ్నం ", "3 ", "గంటలకు ", "చూద్దాం అండి."])
    assert any("3 గంటలకు" in piece for piece in out)
    assert " ".join(out) == "రేపు బుధవారం మధ్యాహ్నం 3 గంటలకు చూద్దాం అండి."


def _ticking() -> Any:
    now = 0.0

    def clock() -> float:
        nonlocal now
        now += 1.0
        return now

    return clock
