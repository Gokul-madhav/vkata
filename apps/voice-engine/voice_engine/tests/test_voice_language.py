"""Multilingual agents speak each reply in that reply's own voice (voice_language.py)."""

from __future__ import annotations

from typing import Any

import pytest
from pipecat.frames.frames import (
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.tests.utils import run_test
from pipecat.transcriptions.language import Language

from voice_engine.conversation.agent import parse_agent
from voice_engine.conversation.providers import build_llm, tts_language_update
from voice_engine.conversation.reply_guide import ReplyLanguageGuide
from voice_engine.conversation.tools import tools_for
from voice_engine.conversation.voice_language import VoiceLanguageSwitcher, detect_language
from voice_engine.settings import VoiceSettings

ALL = ("en-IN", "te-IN", "hi-IN")


def test_detects_the_script_of_a_reply() -> None:
    assert detect_language("हाँ जी, बिल्कुल!", ALL, final=False) == "hi-IN"
    assert detect_language("అవునండి, ఉంది.", ALL, final=False) == "te-IN"
    assert detect_language("Sure, there is.", ALL, final=False) == "en-IN"
    # Mixed: English words inside a Hindi reply stay Hindi.
    assert detect_language("OK, Greenleaf में pool है", ALL, final=False) == "hi-IN"
    # Too little to tell yet; at the end of the reply, English.
    assert detect_language("OK, ", ALL, final=False) is None
    assert detect_language("OK", ALL, final=True) == "en-IN"
    # A language the agent doesn't speak never switches the voice.
    assert detect_language("हाँ जी", ("en-IN", "te-IN"), final=True) is None
    assert detect_language("  ", ALL, final=True) is None


def test_detects_tamil_kannada_and_malayalam() -> None:
    south = ("en-IN", "ta-IN", "kn-IN", "ml-IN")
    assert detect_language("சரி, புரிஞ்சுது.", south, final=False) == "ta-IN"
    assert detect_language("ಸರಿ, ಗೊತ್ತಾಯ್ತು.", south, final=False) == "kn-IN"
    assert detect_language("ശരി, മനസ്സിലായി.", south, final=False) == "ml-IN"
    # English words inside a Tamil reply stay Tamil.
    assert detect_language("OK, site visit எப்போ?", south, final=False) == "ta-IN"
    # Kannada script is next to Telugu in Unicode but is never taken for Telugu.
    assert detect_language("ಸರಿ", ("en-IN", "te-IN"), final=True) is None


def test_english_bits_in_a_telugu_call_keep_the_telugu_voice() -> None:
    te = {"current": "te-IN"}
    assert detect_language("Okay, super!", ALL, final=True, **te) == "te-IN"
    assert detect_language("Okay, super! ", ALL, final=False, **te) is None  # wait for more
    assert detect_language("Okay, super! site visit కి", ALL, final=False, **te) == "te-IN"
    long_english = "Sure, I can explain everything about the project in English."
    assert detect_language(long_english, ALL, final=False, **te) == "en-IN"


def _switcher(changes: list[str]) -> VoiceLanguageSwitcher:
    return VoiceLanguageSwitcher(
        languages=ALL,
        initial="en-IN",
        make_update=lambda lang: {"language": lang},
        on_change=changes.append,
    )


async def test_switches_voice_before_a_hindi_reply_and_back() -> None:
    changes: list[str] = []
    frames: list[Any] = [
        LLMFullResponseStartFrame(),
        LLMTextFrame(text="OK, "),
        LLMTextFrame(text="बिल्कुल"),
        LLMTextFrame(text=" है।"),
        LLMFullResponseEndFrame(),
        LLMFullResponseStartFrame(),
        LLMTextFrame(text="Sure, the swimming pool is on the thirtieth floor of the tower."),
        LLMFullResponseEndFrame(),
    ]
    down, _ = await run_test(
        _switcher(changes),
        frames_to_send=frames,
        expected_down_frames=[
            LLMFullResponseStartFrame,
            TTSUpdateSettingsFrame,  # before any Hindi text reaches the TTS
            LLMTextFrame,
            LLMTextFrame,
            LLMTextFrame,
            LLMFullResponseEndFrame,
            LLMFullResponseStartFrame,
            TTSUpdateSettingsFrame,
            LLMTextFrame,
            LLMFullResponseEndFrame,
        ],
    )
    assert changes == ["hi-IN", "en-IN"]
    texts = [f.text for f in down if isinstance(f, LLMTextFrame)]
    english = "Sure, the swimming pool is on the thirtieth floor of the tower."
    assert texts == ["OK, ", "बिल्कुल", " है।", english]


async def test_fixed_lines_switch_too_and_same_language_sends_nothing() -> None:
    changes: list[str] = []
    await run_test(
        _switcher(changes),
        frames_to_send=[
            TTSSpeakFrame(text="Hello, this is Kavya."),
            TTSSpeakFrame(text="నమస్కారం!"),
            TTSSpeakFrame(text="మీరు ఇంకా లైన్‌లో ఉన్నారా?"),
        ],
        expected_down_frames=[TTSSpeakFrame, TTSUpdateSettingsFrame, TTSSpeakFrame, TTSSpeakFrame],
    )
    assert changes == ["te-IN"]


def test_tts_update_uses_that_languages_voice() -> None:
    agent = parse_agent(
        {
            "organization_id": "00000000-0000-4000-8000-000000000001",
            "agent_id": "00000000-0000-4000-8000-000000000002",
            "agent_version_id": None,
            "version_no": None,
            "name": "Kavya",
            "system_prompt": "x",
            "config": {
                "languages": ["en-IN", "te-IN"],
                "voices": {"en-IN": "simran_en_conversation", "te-IN": "kavitha_te_conversation"},
            },
        }
    )
    delta = tts_language_update(agent, "te-IN")
    assert delta.voice == "kavitha_te_conversation"
    assert str(delta.language.value) == "te-IN"


# ---------- which language to answer in (reply_guide.py) ----------


def _user(text: str) -> Any:
    return {"role": "user", "content": text}


def _talk(*lines: str) -> list[Any]:
    """The call so far: the caller's lines with an answer in between."""
    messages: list[Any] = [_user("(The call has connected.)")]
    for line in lines:
        messages += [{"role": "assistant", "content": "..."}, _user(line)]
    return messages


def _notes(messages: list[Any]) -> list[str]:
    """The language part of every note; the rest of it is about style."""
    lines = [m["content"].rsplit("\n", 1)[-1] for m in messages if m["role"] == "user"][1:]
    return [line.split(".")[0] + ".)" for line in lines]


def test_every_caller_message_says_which_language_to_answer_in() -> None:
    guide = ReplyLanguageGuide(("te-IN", "hi-IN", "en-IN"), "te-IN")
    call = _talk("హా చెప్పండి", "Who gave you my number?", "okay", "चेकअप में कितना टाइम लगता है?", "okay")
    out = guide.annotate(call)
    assert _notes(out) == [
        "(Reply in Telugu.)",
        "(Reply in English.)",
        "(Reply in English.)",
        "(Reply in Hindi.)",
        "(Reply in Hindi.)",
    ]
    assert guide.current == "hi-IN"
    assert out[0] == call[0] and "Reply in" not in str(call)  # the stored call is not changed
    # The prompt cache: what was sent before is sent again unchanged, with new messages after it.
    for length in range(1, len(call)):
        assert guide.annotate(call[:length]) == out[:length]


def test_the_note_names_the_question_the_agent_just_asked() -> None:
    guide = ReplyLanguageGuide(("en-IN",), "en-IN")  # one language: the style note is still there
    call = [_user("(The call has connected.)")]
    call += [{"role": "assistant", "content": "Lovely. Which time suits you, 6 or 7?"}, _user("Hm")]
    call += [{"role": "assistant", "content": "No hurry at all."}, _user("Okay")]
    out = guide.annotate(call)
    assert 'You just asked "Which time suits you, 6 or 7?"' in out[2]["content"]
    assert "You just asked" not in out[4]["content"]


def test_a_system_note_or_another_job_never_changes_the_language() -> None:
    guide = ReplyLanguageGuide(("te-IN", "en-IN"), "te-IN")
    nudge = _user("(System note, not from the caller: the call must end in about 30 seconds.)")
    assert guide.annotate([*_talk("ధర ఎంత?"), nudge])[-1] == nudge
    assert guide.current == "te-IN"
    summing_up = [_user("Conversation history:\nUSER: What is the price of a flat?")]
    assert guide.annotate(summing_up) == summing_up
    assert guide.current == "te-IN"


def test_the_language_survives_the_summary_of_a_long_call() -> None:
    guide = ReplyLanguageGuide(("te-IN", "en-IN"), "te-IN")
    guide.annotate(_talk("What is the price?", "okay"))
    after = [_user("Conversation summary: the caller asked for the price."), _user("okay")]
    for _ in range(2):
        assert guide.annotate(after)[-1]["content"].startswith("okay\n(Reply in English. ")


async def test_the_language_heard_by_the_speech_recognition_counts() -> None:
    guide = ReplyLanguageGuide(("te-IN", "en-IN"), "te-IN")
    said = "వాట్ ఈజ్ ద ప్రైస్"  # English, written in Telugu letters
    assert _notes(guide.annotate(_talk(said))) == ["(Reply in Telugu.)"]
    await run_test(
        guide, frames_to_send=[TranscriptionFrame(said, "caller", "now", Language.EN_IN)]
    )
    assert _notes(guide.annotate(_talk(said))) == ["(Reply in English.)"]


async def test_the_line_goes_to_claude_and_leaves_the_cached_prompt_alone() -> None:
    a = parse_agent(
        {
            "organization_id": "00000000-0000-0000-0000-000000000001",
            "agent_id": "00000000-0000-0000-0000-000000000002",
            "config": {"languages": ["te-IN", "en-IN"]},
        }
    )
    keys = VoiceSettings.model_validate(
        {"environment": "test", "anthropic_api_key": "ak", "sarvam_api_key": "sk"}
    )
    llm = build_llm(a, keys, "a long prompt")
    claude = getattr(llm, "llms", [llm])[0]
    context = LLMContext(messages=_talk("నమస్తే అండి"), tools=tools_for(False))
    plain = await claude._get_llm_invocation_params(context)
    ReplyLanguageGuide(a.languages, a.language).attach(llm)
    first = await claude._get_llm_invocation_params(context)
    assert first["system"] == plain["system"] and first["tools"] == plain["tools"]
    assert "(Reply in Telugu. " in str(first["messages"][-1])

    context.add_messages([{"role": "assistant", "content": "..."}, _user("How much is it?")])
    second = await claude._get_llm_invocation_params(context)
    assert second["system"] == first["system"]
    assert "(Reply in English. " in str(second["messages"][-1])

    def words(message: Any) -> str:  # the cache marker moves on with the call; the words stay
        content = message["content"]
        return content if isinstance(content, str) else "".join(b["text"] for b in content)

    assert [words(m) for m in second["messages"][:3]] == [words(m) for m in first["messages"]]


@pytest.mark.parametrize(("wanted", "expected"), [("en-IN", ["en-IN"]), ("te-IN", [])])
async def test_a_short_english_answer_gets_the_english_voice_when_english_was_asked(
    wanted: str, expected: list[str]
) -> None:
    changes: list[str] = []
    switcher = VoiceLanguageSwitcher(
        languages=ALL,
        initial="te-IN",
        make_update=lambda _lang: SarvamTTSService.Settings(),
        on_change=changes.append,
        wanted=lambda: wanted,
    )
    await run_test(
        switcher,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame("It is 500 rupees."),
            LLMFullResponseEndFrame(),
        ],
    )
    assert changes == expected


async def test_a_telugu_answer_that_starts_in_english_is_telugu_from_its_first_word() -> None:
    """The greeting was in English, the caller spoke Telugu: "Great choice!" is no English reply."""
    changes: list[str] = []
    switcher = VoiceLanguageSwitcher(
        languages=ALL,
        initial="en-IN",
        make_update=lambda _lang: SarvamTTSService.Settings(),
        on_change=changes.append,
        wanted=lambda: "te-IN",
    )
    down, _ = await run_test(
        switcher,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame("Haha! Great choice! "),
            LLMTextFrame("ఎప్పుడు వస్తారు?"),
            LLMFullResponseEndFrame(),
        ],
    )
    kinds = [type(f) for f in down if isinstance(f, TTSUpdateSettingsFrame | LLMTextFrame)]
    assert kinds == [TTSUpdateSettingsFrame, LLMTextFrame, LLMTextFrame]
    assert changes == ["te-IN"]


async def test_a_later_short_word_does_not_change_what_was_heard_before() -> None:
    guide = ReplyLanguageGuide(("te-IN", "en-IN"), "en-IN")
    said = "Kukatpally branch appointment"  # the words don't tell; the speech recognition does
    for text, language in ((said, Language.TE_IN), ("appointment", Language.EN_IN)):
        await run_test(guide, frames_to_send=[TranscriptionFrame(text, "caller", "now", language)])
    assert _notes(guide.annotate(_talk(said, "appointment"))) == ["(Reply in Telugu.)"] * 2
