"""Numbers beside Telugu or Hindi words, said the way people say them.

"3 గంటలకు" is "మూడు గంటలకు", never "three గంటలకు". Plain small numbers stay digits (Sarvam reads
digits in the voice's language correctly, checked by listening back 2026-12-23); only the forms it
reads badly are spelt out here: halves ("3:30", "1.5"), one o'clock and counts of people.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from voice_engine.speech.numbers_en import number_to_words

HINDI, TELUGU = "hi-IN", "te-IN"
# Up to this, a number before a native word is said natively; above it English is what callers
# use ("twenty-five thousand రూపాయలు").
NATIVE_MAX = 100

_TE_HALF = {
    1: "ఒకటిన్నర",
    2: "రెండున్నర",
    3: "మూడున్నర",
    4: "నాలుగున్నర",
    5: "ఐదున్నర",
    6: "ఆరున్నర",
    7: "ఏడున్నర",
    8: "ఎనిమిదిన్నర",
    9: "తొమ్మిదిన్నర",
    10: "పదిన్నర",
    11: "పదకొండున్నర",
    12: "పన్నెండున్నర",
}
_HI_HALF = {1: "डेढ़", 2: "ढाई"} | {
    n: f"साढ़े {word}"
    for n, word in enumerate(
        ("तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह", "बारह"), start=3
    )
}
_HALVES = {TELUGU: _TE_HALF, HINDI: _HI_HALF}
_TE_PEOPLE = {2: "ఇద్దరు", 3: "ముగ్గురు", 4: "నలుగురు", 5: "ఐదుగురు"}
_TO = {TELUGU: "నుంచి", HINDI: "से"}

# Starts of the words that count something (endings vary: గంట, గంటలు, గంటలకు).
_SCALES = {TELUGU: "కోట్ల|కోటి|లక్ష|వేల|వేయి|వంద", HINDI: "करोड़|करोड़|लाख|हज़ार|हज़ार|हजार|सौ"}
_COUNTED = {
    TELUGU: _SCALES[TELUGU] + "|గంట|నిమిష|సెక|రోజు|వార|నెల|సంవత్సర|ఏళ్|శాత|మంది|సార్|రూపాయ",
    HINDI: _SCALES[HINDI] + "|बजे|घंट|मिनट|मिनिट|सेकं|दिन|हफ़्त|हफ़्त|हफ्त|महीन|साल|लोग|बार|रुपय|प्रतिशत",
}

_WORD_VALUE = {number_to_words(n): n for n in range(NATIVE_MAX + 1)}
_WORDS = "|".join(w.replace("-", "[- ]") for w in sorted(_WORD_VALUE, key=len, reverse=True))
_EDGE = r"(?<![\w.,/:+-])"
_AFTER_NUMBER = re.compile(
    rf"(?:\b(?:{_WORDS}|hundred|thousand|lakh|crore|point|and|oh)|\d)[\s,-]*$", re.IGNORECASE
)
_LAST_NUMBER = re.compile(rf"(?:\b\d[\d,.:]*|\b(?:{_WORDS}))$", re.IGNORECASE)


def awaits_counted_word(text: str) -> bool:
    """`text` ends in one number, so the word it counts has not arrived yet. A run of numbers
    ("nine eight seven") is digits being read out: it may be cut anywhere."""
    last = _LAST_NUMBER.search(text)
    return last is not None and not _LAST_NUMBER.search(text[: last.start()].rstrip())


def _patterns(lang: str) -> dict[str, re.Pattern[str]]:
    return {
        "money": re.compile(rf"(?:₹|\bRs\.?)\s?(?=\d[\d,.]*\s?(?:{_SCALES[lang]}))", re.IGNORECASE),
        "word": re.compile(rf"\b({_WORDS})(?=\s+(?:{_COUNTED[lang]}))", re.IGNORECASE),
        "half": re.compile(rf"{_EDGE}(\d{{1,2}})\.50?(?=\s+(?:{_COUNTED[lang]}))"),
    }


_PATTERNS = {lang: _patterns(lang) for lang in (TELUGU, HINDI)}
_TE_CLOCK = re.compile(rf"{_EDGE}(\d{{1,2}}):([0-5]\d)\s?గంటల(కు|కి)")
_HI_CLOCK = re.compile(rf"{_EDGE}(\d{{1,2}}):(00|30)(?=\s?बजे)")
_TE_ONE = re.compile(rf"{_EDGE}1\s+గంట(?!ల)")
_TE_COUNT_PEOPLE = re.compile(rf"{_EDGE}([2-5])\s+మంది(?![\u0C00-\u0C7F])")
_RANGE = re.compile(
    r"(?<![\w/.-])(\d{1,3})\s?[-\u2013]\s?(\d{1,3})(?=\s+[\u0900-\u097F\u0C00-\u0C7F])"
)

Sub = Callable[[re.Pattern[str], Callable[[re.Match[str]], str], str], str]


def _te_clock(m: re.Match[str]) -> str:
    hour, minute, ending = int(m.group(1)), int(m.group(2)), m.group(3)
    hour = hour - 12 if hour > 12 else hour
    if minute == 30 and hour in _TE_HALF:
        return f"{_TE_HALF[hour]} గంటల{ending}"
    if minute:
        return f"{hour} గంటల {minute} నిమిషాల{ending}"
    return f"{hour} గంట{'' if hour == 1 else 'ల'}{ending}"


def _hi_clock(m: re.Match[str]) -> str:
    hour = int(m.group(1))
    hour = hour - 12 if hour > 12 else hour
    return str(hour) if m.group(2) == "00" else _HI_HALF.get(hour, m.group(0))


def native_numbers(text: str, language: str, sub: Sub) -> str:
    """Telugu and Hindi forms, before the English number rules run. `sub` applies and counts."""
    patterns = _PATTERNS.get(language)
    if patterns is None:
        return text

    def digits(m: re.Match[str]) -> str:
        if _AFTER_NUMBER.search(m.string[: m.start()]):  # "two thirty ...": not a plain count
            return m.group(0)
        word = m.group(1).lower()
        value = _WORD_VALUE.get(word, _WORD_VALUE.get(word.replace(" ", "-")))
        return m.group(0) if value is None else str(value)

    text = sub(patterns["money"], lambda _m: "", text)  # "₹2 కోట్లు" is "2 కోట్లు"
    text = sub(patterns["word"], digits, text)
    if language == TELUGU:
        text = sub(_TE_CLOCK, _te_clock, text)
        text = sub(_TE_ONE, lambda _m: "ఒంటి గంట", text)
        text = sub(_TE_COUNT_PEOPLE, lambda m: _TE_PEOPLE[int(m.group(1))], text)
    else:
        text = sub(_HI_CLOCK, _hi_clock, text)
    halves = _HALVES[language]
    text = sub(patterns["half"], lambda m: halves.get(int(m.group(1)), m.group(0)), text)
    return sub(_RANGE, lambda m: f"{m.group(1)} {_TO[language]} {m.group(2)}", text)
