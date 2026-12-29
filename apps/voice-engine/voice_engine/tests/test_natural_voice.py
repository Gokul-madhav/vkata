"""Pauses between sentences, the frozen-line log, and hearing "is this AI?" (call of 2026-12-26)."""

from __future__ import annotations

import asyncio
import contextlib

from pipecat.frames.frames import InputAudioRawFrame, TTSAudioRawFrame, TTSStoppedFrame
from pipecat.tests.utils import run_test

from voice_engine.conversation.keyterms import MAX_TERMS, stt_keyterms
from voice_engine.conversation.tools import FACTS_GUIDE, voice_system_prompt
from voice_engine.delivery.audio_guard import AudioGuard, starts_new_piece
from voice_engine.delivery.line_monitor import LineMonitor
from voice_engine.settings import VoiceSettings
from voice_engine.speech.normalize import normalize
from voice_engine.speech.prepare import clean_for_speech

RATE = 8000
SOUND = b"\x10\x05" * 800  # 100 ms
PIECE_START = bytes(800) + SOUND  # 50 ms of digital silence, then sound


def speech(audio: bytes, context: str = "a") -> TTSAudioRawFrame:
    return TTSAudioRawFrame(audio, RATE, 1, context_id=context)


async def played(guard: AudioGuard, *frames: TTSAudioRawFrame | TTSStoppedFrame) -> list[bytes]:
    down, _ = await run_test(guard, frames_to_send=list(frames))
    return [f.audio for f in down if isinstance(f, TTSAudioRawFrame)]


async def test_a_pause_is_added_between_sentences_only() -> None:
    guard = AudioGuard(sentence_pause_ms=200)
    out = await played(guard, speech(PIECE_START), speech(SOUND), speech(PIECE_START))
    # The first words are not delayed; sound inside a sentence is untouched.
    assert out == [PIECE_START, SOUND, bytes(200 * RATE // 1000 * 2) + PIECE_START]
    assert guard.stats.summary()["sentence_pauses_added"] == 1


async def test_the_next_reply_starts_without_a_pause() -> None:
    guard = AudioGuard(sentence_pause_ms=200)
    out = await played(
        guard, speech(PIECE_START), TTSStoppedFrame(context_id="a"), speech(PIECE_START, "b")
    )
    assert out == [PIECE_START, PIECE_START]


async def test_zero_turns_the_pause_off() -> None:
    out = await played(AudioGuard(), speech(PIECE_START), speech(PIECE_START))
    assert out == [PIECE_START, PIECE_START]


def test_only_digital_silence_before_sound_marks_a_new_sentence() -> None:
    assert starts_new_piece(PIECE_START, RATE)
    assert not starts_new_piece(SOUND, RATE)
    assert not starts_new_piece(b"\x01\x00" * 400 + SOUND, RATE)  # quiet, not digital silence
    assert not starts_new_piece(bytes(1600), RATE)  # nothing but silence


def test_a_frozen_line_is_counted_and_logged(caplog: object) -> None:
    now = [0.0]
    line = LineMonitor(freeze_s=1.0, clock=lambda: now[0])
    for at in (0.0, 0.02, 0.04, 5.54, 5.56):
        now[0] = at
        line.heard()
    assert line.summary() == {
        "line_freezes": 1,
        "line_gap_max_ms": 5500,
        "program_stall_max_ms": 0,
    }
    assert "line froze" in caplog.text  # type: ignore[attr-defined]


async def test_the_line_monitor_passes_audio_on() -> None:
    frame = InputAudioRawFrame(SOUND, RATE, 1)
    down, _ = await run_test(LineMonitor(), frames_to_send=[frame])
    assert [f.audio for f in down if isinstance(f, InputAudioRawFrame)] == [SOUND]


async def test_our_own_stall_is_told_apart_from_the_network() -> None:
    now = [0.0]
    line = LineMonitor(clock=lambda: now[0])
    task = asyncio.create_task(line.watch_program())
    await asyncio.sleep(0.01)
    now[0] = 3.25  # the timer of 0.25 s fires 3 s late
    await asyncio.sleep(0.4)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert line.summary()["program_stall_max_ms"] == 3000


def test_words_for_who_is_calling_are_always_hinted() -> None:
    assert stt_keyterms({})[:3] == ["AI", "robot", "human"]
    many = {"capture_fields": [{"choices": [f"Place{i}" for i in range(80)]}]}
    terms = stt_keyterms(many)
    assert len(terms) == MAX_TERMS and "AI" in terms


def test_every_call_gets_the_unclear_speech_rule() -> None:
    assert "never say you understood" in FACTS_GUIDE
    assert FACTS_GUIDE in voice_system_prompt("base", False)


def test_an_unfilled_field_is_never_read_out() -> None:
    text, _ = clean_for_speech("Term 1 fee ₹{{pending_amount}} pending ఉంది.")
    assert text == "Term 1 fee pending ఉంది."


def test_replies_are_not_cut_in_the_middle_of_a_phrase_by_time() -> None:
    assert VoiceSettings(environment="test").tts_max_aggregation_wait_ms == 0


def test_the_agent_reacts_like_a_person() -> None:
    prompt = voice_system_prompt("base", False, human_like=True)
    assert "Never say thanks for bad news" in prompt
    assert 'never "30th December"' in prompt


def test_dates_are_said_in_the_language_of_the_sentence() -> None:
    def say(text: str, language: str) -> str:
        return normalize(text, language)[0]

    assert say("రేపు, అంటే 30th December న payment చేస్తారు.", "te-IN") == (
        "రేపు, అంటే డిసెంబర్ 30 న payment చేస్తారు."
    )
    assert say("అయితే డిసెంబర్ 31.", "te-IN") == "అయితే డిసెంబర్ 31."
    assert say("Dec 5 కి రండి.", "te-IN") == "డిసెంబర్ 5 కి రండి."
    assert say("आप 30 December को आइए।", "hi-IN") == "आप 30 दिसंबर को आइए।"
    assert say("Pay by 30th December.", "en-IN") == "Pay by thirtieth December."
