"""Speech preparation layer (voice_engine/speech): LLM text -> TTS-ready text."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from pipecat.frames.frames import (
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    TTSTextFrame,
)
from pipecat.tests.utils import run_test
from pydantic import SecretStr

from voice_engine.conversation.agent import parse_agent
from voice_engine.conversation.providers import build_tts, tts_language_update, tts_pace
from voice_engine.conversation.tools import (
    CARE_GUIDE,
    CONVERSATION_GUIDE,
    FACTS_GUIDE,
    voice_system_prompt,
)
from voice_engine.settings import VoiceSettings
from voice_engine.speech import build_preparer
from voice_engine.speech.normalize import script_language
from voice_engine.speech.numbers_en import number_to_words, ordinal_words, year_words
from voice_engine.speech.prepare import (
    MAX_INPUT_CHARS,
    SpeechConfig,
    SpeechPreparer,
    clean_for_speech,
    split_long_sentences,
)
from voice_engine.speech.pronunciation import (
    PronunciationDictionary,
    PronunciationError,
    load_dictionary,
)

INDIC = re.compile(r"[ऀ-ॿఀ-౿]+")


def preparer(**config: Any) -> SpeechPreparer:
    return SpeechPreparer(SpeechConfig(**config), PronunciationDictionary.builtin())


def spoken(text: str, language: str = "en-IN", **config: Any) -> str:
    return preparer(**config).prepare(text, language).text


def indic_words(text: str) -> list[str]:
    return INDIC.findall(text)


# ---------- English numbers ----------


def test_indian_number_words() -> None:
    assert number_to_words(5000) == "five thousand"
    assert number_to_words(150000) == "one lakh fifty thousand"
    assert number_to_words(12_500_000) == "one crore twenty-five lakh"
    assert number_to_words(305) == "three hundred five"
    assert ordinal_words(21) == "twenty-first" and ordinal_words(12) == "twelfth"
    assert ordinal_words(30) == "thirtieth" and ordinal_words(103) == "one hundred third"
    assert year_words(2026) == "twenty twenty-six" and year_words(2005) == "two thousand five"
    assert year_words(1905) == "nineteen oh five"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Your appointment is at 10:30 AM.", "Your appointment is at ten thirty AM."),
        (
            "Your payment of ₹5000 was successful.",
            "Your payment of five thousand rupees was successful.",
        ),
        ("It is ₹1,50,000 only.", "It is one lakh fifty thousand rupees only."),
        ("Pay Rs. 4,999/- now.", "Pay four thousand nine hundred ninety-nine rupees now."),
        ("Just ₹99.50 today.", "Just ninety-nine rupees and fifty paise today."),
        ("Prices from ₹45 lakh.", "Prices from forty-five lakh rupees."),
        ("Get 12.5% off.", "Get twelve point five percent off."),
        ("Come at 5 p.m. Then call.", "Come at five PM. Then call."),
        ("Meet at 14:00 today.", "Meet at two PM today."),
        ("Open at 9:05 am.", "Open at nine oh five AM."),
        ("Visit on 08/12/2026.", "Visit on eighth December twenty twenty-six."),
        ("Due 2026-03-15.", "Due fifteenth March twenty twenty-six."),
        ("From 15th Jan, 2027.", "From fifteenth January twenty twenty-seven."),
        ("By March 5 please.", "By March fifth please."),
        ("It's 3 km away.", "It's three kilometres away."),
        ("We have 2-3 options.", "We have two to three options."),
        ("Founded in 1998.", "Founded in nineteen ninety-eight."),
        ("Over 25,000 customers.", "Over twenty-five thousand customers."),
        ("The 2nd floor.", "The second floor."),
        # Ranges: one price from-to, never "forty-five rupees" and then "50 lakhs".
        ("Flats are ₹45-50 lakhs.", "Flats are forty-five to fifty lakh rupees."),
        ("About ₹2.5-3 crore.", "About two point five to three crore rupees."),
        ("It is ₹500 - ₹800.", "It is five hundred to eight hundred rupees."),
        ("₹1,000-1,500 a visit", "one thousand to one thousand five hundred rupees a visit"),
        ("₹500 - 2 visits", "five hundred rupees - two visits"),
        ("Save 5-10% today.", "Save five to ten percent today."),
        ("Come at 6-7 PM.", "Come at six to seven PM."),
        ("Open 10 AM - 6:30 PM.", "Open ten AM to six thirty PM."),
        ("From 10-12 Dec.", "From ten to twelfth December."),
    ],
)
def test_english_normalization(text: str, expected: str) -> None:
    assert spoken(text) == expected


def test_phone_numbers_and_codes_keep_every_digit() -> None:
    out = spoken("Call +91 98765 43210 or 040-23456789.")
    assert out == (
        "Call plus nine one, nine eight seven six five, four three two one zero "
        "or zero four zero, two three four five six seven eight nine."
    )
    assert spoken("Your OTP is 482913.") == "Your O T P is four eight two nine one three."
    assert spoken("Pincode 500081.") == "Pincode five zero zero zero eight one."


def test_digit_sequences_survive_word_for_word() -> None:
    digits = "9876543210"
    words = spoken(f"My number is {digits}.")
    names = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
    back = "".join(str(names.index(w)) for w in re.findall(r"[a-z]+", words) if w in names)
    assert back == digits


def test_abbreviations() -> None:
    assert spoken("Dr. Rao from Greenleaf Pvt. Ltd. will call.") == (
        "Doctor Rao from Greenleaf Private Limited will call."
    )
    assert spoken("Plot No. 45, approx. 2 hrs etc.") == (
        "Plot number forty-five, approximately two hours et cetera."
    )
    assert spoken("Tea & coffee.") == "Tea and coffee."


def test_names_urls_emails_and_identifiers_are_untouched() -> None:
    for text in (
        "Email info@greenleaf.in today.",
        "Visit www.greenleaf.in/offers?id=42 now.",
        "See https://greenleaf.co/a-1/2026 for details.",
        "Vehicle TS09AB1234 is ready.",
        "Door 8-2-293/82, Banjara Hills.",
        "Your PAN is ABCDE1234F.",
        "We are open 24/7.",
        "Sri Venkateswara Residency, Kukatpally.",
    ):
        assert spoken(text) == text


# ---------- Hindi, Telugu and mixed ----------


def test_telugu_words_are_preserved() -> None:
    text = "మీ appointment రేపు ఉంది, మీకు ఏ టైం కుదురుతుంది?"
    assert spoken(text, "te-IN") == text
    out = spoken("మీ payment ₹5000 successful అయింది, 10% discount కూడా ఉంది.", "en-IN")
    assert out == ("మీ payment five thousand రూపాయలు successful అయింది, 10 శాతం discount కూడా ఉంది.")
    assert script_language(out, "en-IN") == "te-IN"


def test_hindi_words_are_preserved() -> None:
    text = "जी बिल्कुल, मैं आपको अभी बता रही हूँ।"
    assert spoken(text, "hi-IN") == text
    out = spoken("आपका ₹5,000 का पेमेंट हो गया, 2nd floor पर आइए। OTP 4321 है।")
    assert out == (
        "आपका five thousand रुपये का पेमेंट हो गया, second floor पर आइए। O T P four three two one है।"
    )


@pytest.mark.parametrize(
    "text",
    [
        "OK, Greenleaf में pool है और site visit के लिए 10:30 AM ठीक रहेगा?",
        "Okay, super! site visit కి 10:30 AM free గా ఉంటారా?",
        "రూ. 500 advance కట్టండి, మిగతాది later.",
        "हाँ जी, रु. 500 advance देना होगा।",
    ],
)
def test_code_switched_sentences_keep_every_native_word(text: str) -> None:
    out = spoken(text)
    # Every Hindi/Telugu word is still there, in order, in its own script.
    expected = [w for w in indic_words(text) if w not in {"रु", "రూ"}]
    assert [w for w in indic_words(out) if w not in {"रुपये", "రూపాయలు"}] == expected
    # English words are not translated or transliterated.
    for word in ("Greenleaf", "pool", "site", "visit", "super", "free", "advance", "later"):
        assert (word in text) == (word in out)


def test_hindi_and_telugu_say_numbers_in_english_by_default() -> None:
    # Indian callers say numbers in English inside Telugu/Hindi; the unit word stays native.
    assert spoken("మీ fee ₹25,000 అండి.", "te-IN") == "మీ fee twenty-five thousand రూపాయలు అండి."
    assert spoken("మీ slot 10:30 కి.", "te-IN") == "మీ slot ten thirty కి."
    assert spoken("10% discount ఉంది.", "te-IN") == "10 శాతం discount ఉంది."
    assert spoken("కాల్ 9876543210 కి.", "te-IN") == (
        "కాల్ nine eight seven six five, four three two one zero కి."
    )
    assert spoken("कुल 25 लोग।", "hi-IN") == "कुल 25 लोग।"
    assert spoken("₹2 lakh तक।", "hi-IN") == "two lakh रुपये तक।"
    # A digit glued to a native suffix is a native word: Sarvam reads it ("5వ" = fifth).
    assert spoken("వాడు 5వ క్లాస్.", "te-IN") == "వాడు 5వ క్లాస్."


@pytest.mark.parametrize(
    ("language", "text", "expected"),
    [
        # Digits before a native word are left for Sarvam, which reads them natively.
        ("te-IN", "రేపు 3 గంటలకు చూద్దాం.", "రేపు 3 గంటలకు చూద్దాం."),
        ("te-IN", "రేపు three గంటలకు చూద్దాం.", "రేపు 3 గంటలకు చూద్దాం."),
        ("te-IN", "Two నిమిషాలు మాట్లాడొచ్చా?", "2 నిమిషాలు మాట్లాడొచ్చా?"),
        ("te-IN", "forty five నిమిషాలు", "45 నిమిషాలు"),
        ("te-IN", "2 కోట్ల budget", "2 కోట్ల budget"),
        ("te-IN", "₹2 కోట్లు", "2 కోట్లు"),
        ("te-IN", "₹1.5 కోట్లు", "ఒకటిన్నర కోట్లు"),
        ("te-IN", "₹50 మాత్రమే", "50 రూపాయలు మాత్రమే"),
        ("te-IN", "3:30 గంటలకు", "మూడున్నర గంటలకు"),
        ("te-IN", "15:00 గంటలకు", "3 గంటలకు"),
        ("te-IN", "3:15 గంటలకు", "3 గంటల 15 నిమిషాలకు"),
        ("te-IN", "1 గంటకు రండి", "ఒంటి గంటకు రండి"),
        ("te-IN", "4 మంది వస్తారా?", "నలుగురు వస్తారా?"),
        ("te-IN", "2-3 రోజులు", "2 నుంచి 3 రోజులు"),
        ("te-IN", "₹45-50 లక్షలు", "45 నుంచి 50 లక్షలు"),
        ("te-IN", "₹500-800 మధ్య", "five hundred నుంచి eight hundred రూపాయలు మధ్య"),
        ("hi-IN", "5-10% छूट", "5 से 10 प्रतिशत छूट"),
        ("hi-IN", "कल three बजे", "कल 3 बजे"),
        ("hi-IN", "कल 3:30 बजे", "कल साढ़े तीन बजे"),
        ("hi-IN", "1.5 करोड़", "डेढ़ करोड़"),
        # Beside English words, and for big amounts, numbers stay English.
        ("te-IN", "3 BHK కావాలా?", "three B H K కావాలా?"),
        ("te-IN", "two thirty గంటలకు", "two thirty గంటలకు"),
        ("te-IN", "3 PM కి రండి", "three PM కి రండి"),
        ("te-IN", "25,000 కట్టండి", "twenty-five thousand కట్టండి"),
    ],
)
def test_numbers_beside_native_words_are_native(language: str, text: str, expected: str) -> None:
    assert spoken(text, language) == expected


def test_native_digits_are_left_for_sarvam_when_english_numbers_are_off() -> None:
    assert spoken("మీ slot 10:30 కి.", "te-IN", english_numbers=False) == "మీ slot 10:30 కి."
    assert spoken("कुल 25 लोग।", "hi-IN", english_numbers=False) == "कुल 25 लोग।"
    assert spoken("₹5000 కట్టండి.", "te-IN", english_numbers=False) == "5000 రూపాయలు కట్టండి."


def test_language_comes_from_the_script_then_the_voice() -> None:
    assert script_language("हाँ जी", "en-IN") == "hi-IN"
    assert script_language("అవునండి", "en-IN") == "te-IN"
    assert script_language("சரி", "en-IN") == "ta-IN"
    assert script_language("ಸರಿ", "en-IN") == "kn-IN"
    assert script_language("ശരി", "en-IN") == "ml-IN"
    assert script_language("Sure.", "te-IN") == "en-IN"
    assert script_language("₹5000.", "te-IN") == "te-IN"  # digits alone: the voice's language
    assert preparer().prepare("₹5000.", "te-IN").text == "five thousand రూపాయలు."


# ---------- cleaning, formatting, odd input ----------


def test_tts_safe_cleanup() -> None:
    out, changes = clean_for_speech("**Great!** 😊 Here's the plan:\n- Visit\n- Book [smiles]")
    assert out == "Great! Here's the plan: Visit. Book" and changes > 0
    assert clean_for_speech("Really?? Wow!!!")[0] == "Really? Wow!"
    assert clean_for_speech(" Hello there. ")[0] == " Hello there. "  # spacing between pieces
    # Zero-width joiners inside Telugu/Hindi words are kept.
    assert clean_for_speech("లైన్‌లో ఉన్నారా?")[0] == "లైన్‌లో ఉన్నారా?"


def test_empty_and_invalid_input() -> None:
    p = preparer()
    assert p.prepare("").text == ""
    assert p.prepare("   ").text == ""
    assert p.prepare(None).text == ""
    assert p.prepare(42).text == ""
    assert p.prepare("😊").text == ""
    assert p.prepare("?").text == "?"


def test_long_sentences_split_at_their_own_comma() -> None:
    sentence = (
        "We have many options for you, including two and three bedroom homes near the lake, "
        "and every one of them comes with parking, a clubhouse, a pool and a play area."
    )
    out, splits = split_long_sentences(sentence, 100, "en-IN")
    assert splits >= 1 and out.count(".") == 1 + splits
    assert re.sub(r"[.,]", "", out).split() == re.sub(r"[.,]", "", sentence).split()
    assert split_long_sentences(sentence, 1000, "en-IN") == (sentence, 0)
    hindi, _ = split_long_sentences("क" * 40 + ", " + "ख" * 40, 50, "hi-IN")
    assert "।" in hindi


def test_very_long_responses_are_bounded() -> None:
    long_reply = "We will call you at 10:30 AM tomorrow. " * 300
    p = preparer()
    started = time.perf_counter()
    out = p.prepare(long_reply).text
    assert (time.perf_counter() - started) < 0.5
    assert len(long_reply) > MAX_INPUT_CHARS and "10:30" in out  # cleaned only, not rewritten
    medium = "We will call you at 10:30 AM tomorrow. " * 50
    assert "ten thirty AM" in p.prepare(medium).text


def test_meaning_is_preserved() -> None:
    text = "Sure! Your visit is on 15th Jan at 11 AM, and the token amount is ₹25,000."
    out = spoken(text)
    assert out == (
        "Sure! Your visit is on fifteenth January at eleven AM, and the token amount is "
        "twenty-five thousand rupees."
    )
    assert out.count("?") == text.count("?") and out.endswith(".")


# ---------- pronunciation dictionary ----------


def test_builtin_dictionary_matches_whole_words_case_sensitively() -> None:
    d = PronunciationDictionary.builtin()
    assert d.apply("Pay by UPI, EMI or GST invoice.", "en-IN") == (
        "Pay by U P I, E M I or G S T invoice.",
        3,
    )
    assert d.apply("upi and EMIs and REMIT", "en-IN") == ("upi and EMIs and REMIT", 0)
    # The English block also applies inside Hindi and Telugu replies.
    assert d.apply("आपकी EMI तैयार है", "hi-IN")[0] == "आपकी E M I तैयार है"


def test_dictionary_layers_and_language_blocks() -> None:
    org = PronunciationDictionary.from_mapping(
        {
            "pronunciations": {
                "en-IN": {"Greenleaf": "Green leaf", "EMI": "ee em eye"},
                "te-IN": {"హైదరాబాద్": "హైద్రాబాద్"},
                "hi-IN": {"Greenleaf": "ग्रीनलीफ़"},
            }
        }
    )
    merged = PronunciationDictionary.builtin().merge(org)
    assert merged.apply("Greenleaf EMI", "en-IN")[0] == "Green leaf ee em eye"
    assert merged.apply("Greenleaf में", "hi-IN")[0] == "ग्रीनलीफ़ में"  # own language first
    assert merged.apply("హైదరాబాద్ లో", "te-IN")[0] == "హైద్రాబాద్ లో"
    # A word inside a longer Telugu word is not touched.
    assert merged.apply("హైదరాబాద్‌లో", "te-IN")[0] == "హైదరాబాద్‌లో"
    assert len(merged) == len(PronunciationDictionary.builtin()) + 3


def test_invalid_dictionaries_are_refused(tmp_path: Path) -> None:
    for bad in (
        {},
        {"pronunciations": {"fr-FR": {"a": "b"}}},
        {"pronunciations": {"en-IN": {"a": ""}}},
        {"pronunciations": {"en-IN": {"a": 5}}},
        {"pronunciations": {"en-IN": ["a"]}},
    ):
        with pytest.raises(PronunciationError):
            PronunciationDictionary.from_mapping(bad)
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    # A broken deployment file never stops calls: the built-in dictionary still loads.
    assert len(load_dictionary(str(broken))) == len(PronunciationDictionary.builtin())
    good = tmp_path / "org.json"
    good.write_text(json.dumps({"pronunciations": {"en-IN": {"Vakta": "Vaktaa"}}}), "utf-8")
    assert load_dictionary(str(good)).apply("Vakta", "en-IN")[0] == "Vaktaa"


def test_dictionary_never_rewrites_links() -> None:
    p = preparer()
    assert p.prepare("Pay at upi.greenleaf.in/GST now.").text == "Pay at upi.greenleaf.in/GST now."


# ---------- switches ----------


def test_feature_switches() -> None:
    text = "Pay ₹5000 by UPI."
    assert spoken(text) == "Pay five thousand rupees by U P I."
    assert spoken(text, normalization=False) == "Pay ₹5000 by U P I."
    assert spoken(text, pronunciation=False) == "Pay five thousand rupees by UPI."
    assert spoken(text, normalization=False, pronunciation=False) == text

    def keyed(**kw: Any) -> VoiceSettings:
        return VoiceSettings(environment="test", **kw)

    assert build_preparer(keyed(speech_preprocessing_enabled=False), "en-IN") is None
    on = build_preparer(keyed(), "te-IN")
    assert on is not None and on.language == "te-IN" and on.dictionary is not None
    off = build_preparer(keyed(pronunciation_dictionary_enabled=False), "en-IN")
    assert off is not None and off.dictionary is None


def test_human_like_prompt_is_a_switch() -> None:
    assert CONVERSATION_GUIDE in voice_system_prompt("base", False, human_like=True)
    assert CONVERSATION_GUIDE not in voice_system_prompt("base", False)
    # Calm with upset callers, honest about being an AI: on every call, whatever the setting.
    assert CARE_GUIDE in voice_system_prompt("base", False)
    assert FACTS_GUIDE in voice_system_prompt("base", False)
    assert "Never say or hint that you are human" in CARE_GUIDE
    prompt = voice_system_prompt("base", True, human_like=True)
    assert prompt.index("Natural phone conversation") < prompt.index("## Tools")
    assert "transfer_to_human" in prompt


async def test_a_failing_rule_speaks_the_original_text() -> None:
    p = preparer()

    def boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("rule bug")

    p.prepare = boom  # type: ignore[method-assign]
    assert await p.tts_transform("₹5000", "sentence") == "₹5000"
    assert p.stats.failures == 1


# ---------- performance ----------


async def test_preparation_is_fast_and_measured() -> None:
    p = preparer()
    corpus = [
        "Your appointment is at 10:30 AM.",
        "Your payment of ₹5000 was successful, and ₹1,50,000 is due on 08/12/2026.",
        "మీ payment ₹5000 successful అయింది, 10% discount కూడా ఉంది.",
        "आपका ₹5,000 का पेमेंट हो गया, OTP 4321 है।",
        "Sure, Greenleaf Pvt. Ltd. is 3 km from the station; call 98765 43210.",
    ]
    for _ in range(200):
        for text in corpus:
            await p.tts_transform(text, "sentence")
    summary = p.stats.summary()
    assert summary["speech_pieces"] == 1000 and summary["speech_failures"] == 0
    # Generous ceilings for slow CI machines; measured locally p50 ~0.1 ms, p95 ~0.3 ms.
    assert summary["speech_prep_p50_ms"] < 2
    assert summary["speech_prep_p95_ms"] < 5


# ---------- integration: LLM text -> speech preparation -> Sarvam TTS ----------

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


def offline_sarvam(transforms: list[tuple[str, Any]] | None) -> tuple[Any, list[str]]:
    """The real SarvamTTSService from build_tts, with its websocket replaced by a recorder that
    answers each text with a little audio, the way Sarvam's receive loop delivers it."""
    settings = VoiceSettings(environment="test", sarvam_api_key=SecretStr("sk-test"))
    tts = build_tts(parse_agent(AGENT), settings, 8000, text_transforms=transforms)
    sent: list[str] = []

    async def send_text(text: str) -> None:
        sent.append(text)
        context_id = tts.get_active_audio_context_id()
        if context_id and tts.audio_context_available(context_id):
            audio = TTSAudioRawFrame(b"\x00" * 320, 8000, 1, context_id=context_id)
            await tts.append_to_audio_context(context_id, audio)

    tts._connect = AsyncMock()
    tts._disconnect = AsyncMock()
    tts._send_text = send_text
    return tts, sent


def test_build_tts_registers_the_preparer_and_keeps_voice_settings() -> None:
    p = preparer()
    tts, _ = offline_sarvam([("*", p.tts_transform)])
    assert ("*", p.tts_transform) in tts._text_transforms
    assert tts._settings.voice == "simran_en_conversation"
    assert tts._settings.model == "bulbul:v4-flash"
    plain, _ = offline_sarvam(None)
    assert plain._text_transforms == []


def _agent_with(languages: list[str], speed: float) -> Any:
    cfg = {**AGENT["config"], "languages": languages, "speaking_speed": speed}
    return parse_agent({**AGENT, "config": cfg})


def test_tts_pace_is_brisker_but_softened_for_telugu_only() -> None:
    assert tts_pace(_agent_with(["en-IN"], 1.25)) == 1.25
    assert tts_pace(_agent_with(["hi-IN"], 1.5)) == 1.5
    assert tts_pace(_agent_with(["te-IN"], 1.25)) == 1.18
    assert tts_pace(_agent_with(["te-IN"], 2.0)) == 1.55
    assert tts_pace(_agent_with(["en-IN", "te-IN"], 1.25)) == 1.18
    assert tts_pace(_agent_with(["te-IN"], 1.0)) == 1.05
    assert tts_pace(_agent_with(["te-IN"], 0.8)) == 0.84
    settings = VoiceSettings(environment="test", sarvam_api_key=SecretStr("sk-test"))
    assert build_tts(_agent_with(["te-IN"], 1.25), settings, 8000)._settings.pace == 1.18


def test_a_fast_voice_gets_its_own_pace_also_after_a_switch() -> None:
    agent = _agent_with(["te-IN", "hi-IN"], 1.0)
    agent.voices.update({"te-IN": "bindu_te_customer", "hi-IN": "ritu_hi_conversation"})
    assert tts_pace(agent) == 0.95
    assert tts_language_update(agent, "hi-IN").pace == 1.05
    assert tts_language_update(agent, "te-IN").pace == 0.95


async def test_sarvam_gets_prepared_text_and_the_transcript_keeps_the_original() -> None:
    p = preparer()
    tts, sent = offline_sarvam([("*", p.tts_transform)])
    reply = "Your payment of ₹5000 was successful. See you at 10:30 AM!"
    down, _ = await run_test(
        tts,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame(text="Your payment of ₹5000 "),
            LLMTextFrame(text="was successful. See you at 10:30 AM!"),
            LLMFullResponseEndFrame(),
        ],
    )
    to_voice = " ".join(s.strip() for s in sent)
    assert to_voice == (
        "Your payment of five thousand rupees was successful. See you at ten thirty AM!"
    )
    # What the transcript and LLM context are built from: the LLM's own words.
    transcript = "".join(f.text for f in down if isinstance(f, TTSTextFrame))
    assert transcript.replace(" ", "") == reply.replace(" ", "")
    assert "rupees" not in transcript
    assert p.stats.pieces == 2


async def test_fixed_lines_are_prepared_too() -> None:
    p = preparer()
    tts, sent = offline_sarvam([("*", p.tts_transform)])
    await run_test(tts, frames_to_send=[TTSSpeakFrame(text="Call us on 1800 123 4567.")])
    expected = "Call us on one eight zero zero, one two three, four five six seven."
    assert sent and sent[0].strip() == expected


async def test_without_the_layer_sarvam_gets_the_llm_text_unchanged() -> None:
    tts, sent = offline_sarvam(None)
    await run_test(
        tts,
        frames_to_send=[
            LLMFullResponseStartFrame(),
            LLMTextFrame(text="Pay ₹5000 by UPI."),
            LLMFullResponseEndFrame(),
        ],
    )
    assert [s.strip() for s in sent] == ["Pay ₹5000 by UPI."]
