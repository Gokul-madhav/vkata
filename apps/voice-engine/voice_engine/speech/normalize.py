"""Language-aware text normalization: written forms the voice may misread become spoken forms.

Rules by the language of the text being spoken (its script decides: Devanagari = Hindi,
Telugu script = Telugu, English letters only = English):

- English: numbers, money, dates, times, percentages, units and ordinals become English words,
  the Indian way ("₹1,50,000" -> "one lakh fifty thousand rupees", "10:30 AM" -> "ten thirty
  AM", "08/12/2026" -> "eighth December twenty twenty-six", day first as in India).
- Hindi / Telugu, numbers in English (default, SPEECH_NUMBERS_IN_ENGLISH): Indian callers say
  numbers in English inside Hindi or Telugu ("five thousand రూపాయలు", "ten thirty కి"), so
  amounts, times, dates, phone numbers and plain numbers get the English words above, while the
  word for the unit stays native ("₹5000" -> "five thousand రూపాయలు"). But a number up to 100
  right before a native word is said natively ("3 గంటలకు" -> "మూడు గంటలకు", never "three
  గంటలకు"; "10%" -> "10 శాతం"): digits are left for Sarvam, odd forms are in numbers_native.py.
  A digit glued to a Telugu/Hindi suffix ("5వ", "3रा") is left for Sarvam to read natively.
- Hindi / Telugu, numbers native (SPEECH_NUMBERS_IN_ENGLISH=false): digits stay digits and
  Sarvam reads them in the voice's language ("ఒకటి రెండు"); only symbols get the native word
  ("₹5000" -> "5000 రూపాయలు").
  Hindi and Telugu words are never changed or transliterated.
- Every language: phone numbers, OTPs, PINs, codes and long digit runs are read digit by digit
  (the exact digits matter), ordinals ("2nd" -> "second") and common English abbreviations
  ("Dr.", "No. 5", "Pvt. Ltd.") are expanded.

Never changed: URLs, email addresses, and identifiers that mix letters and digits ("A1",
"TS09AB1234", "v4") or chain digits with separators ("8-2-293/82"). They are swapped for
placeholders first and put back unchanged at the end (`Protected`).

All of this is regular expressions over one sentence: well under a millisecond, no network.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from voice_engine.speech.numbers_en import (
    MAX_WORDS,
    ONES,
    decimal_to_words,
    digits_to_words,
    number_to_words,
    ordinal_words,
    year_words,
)
from voice_engine.speech.numbers_native import NATIVE_MAX, TO, native_numbers

ENGLISH, HINDI, TELUGU = "en-IN", "hi-IN", "te-IN"
TAMIL, KANNADA, MALAYALAM = "ta-IN", "kn-IN", "ml-IN"
BENGALI, MARATHI, GUJARATI = "bn-IN", "mr-IN", "gu-IN"
PUNJABI, ODIA = "pa-IN", "od-IN"
RUPEES = {
    HINDI: "रुपये",
    TELUGU: "రూపాయలు",
    TAMIL: "ரூபாய்",
    KANNADA: "ರೂಪಾಯಿ",
    MALAYALAM: "രൂപ",
    BENGALI: "টাকা",
    MARATHI: "रुपये",
    GUJARATI: "રૂપિયા",
    PUNJABI: "ਰੁਪਏ",
    ODIA: "ଟଙ୍କା",
}
PERCENT = {
    HINDI: "प्रतिशत",
    TELUGU: "శాతం",
    TAMIL: "சதவீதம்",
    KANNADA: "ಶೇಕಡಾ",
    MALAYALAM: "ശതമാനം",
    BENGALI: "শতাংশ",
    MARATHI: "टक्के",
    GUJARATI: "ટકા",
    PUNJABI: "ਪ੍ਰਤੀਸ਼ਤ",
    ODIA: "ପ୍ରତିଶତ",
}
# Unicode block of each Indian script we speak. Order breaks ties: a reply with as many Telugu
# as Devanagari letters is Telugu (Hindi first only when it has more).
SCRIPTS: tuple[tuple[str, int, int], ...] = (
    (TELUGU, 0x0C00, 0x0C7F),
    (KANNADA, 0x0C80, 0x0CFF),
    (TAMIL, 0x0B80, 0x0BFF),
    (MALAYALAM, 0x0D00, 0x0D7F),
    (HINDI, 0x0900, 0x097F),  # Marathi too: the caller of script_counts tells them apart
    (BENGALI, 0x0980, 0x09FF),
    (PUNJABI, 0x0A00, 0x0A7F),
    (GUJARATI, 0x0A80, 0x0AFF),
    (ODIA, 0x0B00, 0x0B7F),
)
# Languages that end a sentence with a danda.
DANDA = frozenset({HINDI, BENGALI, PUNJABI, ODIA})


def script_counts(text: str) -> tuple[dict[str, int], int]:
    """Letters per Indian script (by language) and the number of English letters."""
    counts = dict.fromkeys((lang for lang, _, _ in SCRIPTS), 0)
    latin = 0
    for ch in text:
        code = ord(ch)
        if ch.isascii():
            latin += ch.isalpha()
            continue
        for lang, lo, hi in SCRIPTS:
            if lo <= code <= hi:
                counts[lang] += 1
                break
    return counts, latin


# ---------------------------------------------------------------- protected spans

_PH_OPEN, _PH_CLOSE, _PH_BASE = "\ue000", "\ue001", 0xE100
_PH_MAX = 0x1000
PLACEHOLDER = re.compile(f"{_PH_OPEN}(.){_PH_CLOSE}")
# Characters that may not touch a number for it to count as a standalone number.
_NOT_NUM_EDGE = r"\w\ue000-\uf8ff"

URL = re.compile(
    r"(?:\bhttps?://|\bwww\.)\S+"
    r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|co|io|ai|app|gov|edu|info|biz)\b(?:/\S*)?",
    re.IGNORECASE,
)
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
IDENTIFIER = re.compile(
    r"(?<![\w/-])(?=[\w/-]*\d)(?=[\w/-]*[A-Za-z])[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)*(?![\w/-])"
    r"|(?<![\w/-])\d+(?:[-/]\d+){2,}(?![\w/-])"
)


class Protected:
    """Spans that must reach the TTS exactly as written, held aside while rules run."""

    def __init__(self) -> None:
        self._spans: list[str] = []

    def _hold(self, match: re.Match[str]) -> str:
        if len(self._spans) >= _PH_MAX:
            return match.group(0)
        self._spans.append(match.group(0))
        return f"{_PH_OPEN}{chr(_PH_BASE + len(self._spans) - 1)}{_PH_CLOSE}"

    def protect(self, pattern: re.Pattern[str], text: str) -> str:
        return pattern.sub(self._hold, text)

    def protect_links(self, text: str) -> str:
        return self.protect(URL, self.protect(EMAIL, text))

    def restore(self, text: str) -> str:
        return PLACEHOLDER.sub(lambda m: self._spans[ord(m.group(1)) - _PH_BASE], text)

    def __len__(self) -> int:
        return len(self._spans)


def strip_placeholders(text: str) -> str:
    """Defensive: never let a placeholder character reach the voice."""
    return re.sub(f"[{_PH_OPEN}{_PH_CLOSE}\ue100-\uf0ff]", "", text)


# ---------------------------------------------------------------- language of a piece of text


def script_language(text: str, default: str) -> str:
    """The language of the Indian script with most letters (Devanagari = Hindi, Telugu, Tamil,
    Kannada, Malayalam...), English if only English letters, else `default` (the voice's current
    language: digits and symbols alone say nothing). Devanagari is Marathi while the voice
    speaks Marathi."""
    counts, latin = script_counts(text)
    best = max(counts, key=lambda lang: counts[lang])
    if counts[best]:
        return MARATHI if best == HINDI and default == MARATHI else best
    if latin:
        return ENGLISH
    return default


# ---------------------------------------------------------------- rules

_AMOUNT = r"\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"
_SCALE = r"(?:\s?(lakhs?|crores?|thousand|k|L|Cr|cr)\b)?"
CURRENCY_PREFIX = re.compile(
    rf"(?:₹|\b(?i:rs)\.?|\bINR|(?<![\u0900-\u097F])रु\.?|(?<![\u0C00-\u0C7F])రూ\.?)"
    rf"\s?({_AMOUNT}){_SCALE}(?:\s?/-)?"
)
CURRENCY_SUFFIX = re.compile(
    rf"(?<![{_NOT_NUM_EDGE}.,])({_AMOUNT}){_SCALE}"
    r"(?:\s?/-|\s?(?i:rs)\b(?:\.(?=\s+[a-z\d]))?)"
)
# Ranges, joined before the rules for one amount see them: "₹45-50 lakhs" is "forty-five to fifty
# lakh rupees", not "forty-five rupees" and then "50 lakhs".
_DASH = r"\s?[-\u2013]\s?"
_MARK = r"₹|\b(?i:rs)\.?|\bINR|\$"
_ANY_SCALE = (
    r"\s?(?:(?:lakhs?|crores?|thousand|k|L|Cr|cr)\b|లక్ష|కోట్ల|కోటి|వేల|लाख|करोड़|करोड़|हज़ार|हज़ार|हजार)"
)
MONEY_RANGE = re.compile(
    rf"({_MARK})\s?({_AMOUNT})({_ANY_SCALE}\w*)?{_DASH}({_MARK})?\s?({_AMOUNT})"
    rf"(?![\d%:/-]|[.,]\d)({_ANY_SCALE})?"
)
PERCENT_RANGE = re.compile(
    rf"(?<![{_NOT_NUM_EDGE}.,-])(\d+(?:\.\d+)?)\s?%?{_DASH}(?=\d+(?:\.\d+)?\s?%)"
)
_AMPM = r"[AaPp]\.?\s?[Mm]\b\.?"
TIME_RANGE = re.compile(
    rf"(?<![{_NOT_NUM_EDGE}:.,-])(?:(\d{{1,2}}(?:[:.][0-5]\d)?(?:\s?{_AMPM})?){_DASH}"
    rf"(?=\d{{1,2}}(?:[:.][0-5]\d)?\s?{_AMPM})"
    rf"|(\d{{1,2}}:[0-5]\d){_DASH}(?=\d{{1,2}}:[0-5]\d(?![\w:])))"
)
DOLLARS = re.compile(rf"\$\s?({_AMOUNT}){_SCALE}")
_SCALE_WORDS = {
    "k": "thousand",
    "thousand": "thousand",
    "l": "lakh",
    "lakh": "lakh",
    "lakhs": "lakh",
    "cr": "crore",
    "crore": "crore",
    "crores": "crore",
}

PERCENTAGE = re.compile(rf"(?<![{_NOT_NUM_EDGE}.])(\d+(?:\.\d+)?)\s?%")

TIME_AMPM = re.compile(
    rf"(?<![{_NOT_NUM_EDGE}:.])(\d{{1,2}})(?:[:.]([0-5]\d))?\s?([AaPp])\.?\s?[Mm]\b(\.?)"
)
TIME_24H = re.compile(rf"(?<![{_NOT_NUM_EDGE}:.])([01]?\d|2[0-3]):([0-5]\d)(?![\w:])")

MONTHS = {
    "jan": "January",
    "feb": "February",
    "mar": "March",
    "apr": "April",
    "may": "May",
    "jun": "June",
    "jul": "July",
    "aug": "August",
    "sep": "September",
    "sept": "September",
    "oct": "October",
    "nov": "November",
    "dec": "December",
}
MONTH_NAMES = list(dict.fromkeys(MONTHS.values()))
# In a Telugu or Hindi sentence a date is said in that language ("డిసెంబర్ 30", and Sarvam reads
# the digits natively), not "thirtieth December".
NATIVE_MONTHS = {
    "te-IN": [
        "జనవరి",
        "ఫిబ్రవరి",
        "మార్చి",
        "ఏప్రిల్",
        "మే",
        "జూన్",
        "జూలై",
        "ఆగస్టు",
        "సెప్టెంబర్",
        "అక్టోబర్",
        "నవంబర్",
        "డిసెంబర్",
    ],
    "hi-IN": [
        "जनवरी",
        "फ़रवरी",
        "मार्च",
        "अप्रैल",
        "मई",
        "जून",
        "जुलाई",
        "अगस्त",
        "सितंबर",
        "अक्टूबर",
        "नवंबर",
        "दिसंबर",
    ],
}


def _month_name(token: str) -> str:
    """ "Dec" / "December" -> "December"."""
    key = token.rstrip(".").lower()
    return MONTHS.get(key) or MONTHS.get(key[:3], token)


_MONTH = (
    r"(January|February|March|April|May|June|July|August|September|October|November|December"
    r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\b(?:\.(?=\s+[a-z\d]))?"
)
_ORD = r"(?:st|nd|rd|th)?"
DATE_DAY_MONTH = re.compile(rf"\b(\d{{1,2}}){_ORD}(?:\s+of)?\s+{_MONTH}(?:,?\s+(\d{{4}})\b)?")
DATE_RANGE = re.compile(rf"(?<![\w/.,-])(\d{{1,2}}){_ORD}{_DASH}(?=\d{{1,2}}{_ORD}\s+{_MONTH})")
DATE_MONTH_DAY = re.compile(rf"\b{_MONTH}\s+(\d{{1,2}}){_ORD}\b(?:,?\s+(\d{{4}})\b)?")
DATE_NUMERIC = re.compile(r"(?<![\w/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})(?![\w/-]|\.\d)")
DATE_ISO = re.compile(r"(?<![\w/-])(\d{4})-(\d{2})-(\d{2})(?![\w/-])")

PHONE_MOBILE = re.compile(r"(?<![\w+])(\+91[\s-]?|0)?([6-9]\d{4})[\s-]?(\d{5})(?!\w)")
PHONE_TOLL_FREE = re.compile(r"(?<!\w)(1800|1860)[\s-]?(\d{3})[\s-]?(\d{4})(?!\w)")
PHONE_LANDLINE = re.compile(r"(?<![\w+])(0\d{2,4})[\s-](\d{6,8})(?!\w)")
CODE_AFTER_KEYWORD = re.compile(
    r"\b((?i:otp|pin|pin\s?code|pincode|code|id|ref|reference|order|booking|account|a/c)\b"
    r"(?:\s*(?i:no\.?|number|is|was|:|#|-))*\s*)(\d{3,6})(?![\w]|[.,]\d)"
)
# Six or more digits in one run (pincodes, IDs, account numbers) are digits, not an amount.
LONG_DIGITS = re.compile(rf"(?<![{_NOT_NUM_EDGE}.,])(\d{{6,}})(?![\w]|[.,]\d)")

UNIT = re.compile(
    r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s?(sq\.?\s?ft|sqft|sft|kms?|kgs?|hrs?|mins?|secs?|ml|cm|mm|gm)"
    r"(?!\w)",
    re.IGNORECASE,
)
_UNIT_WORDS = {
    "sqft": ("square foot", "square feet"),
    "sft": ("square foot", "square feet"),
    "km": ("kilometre", "kilometres"),
    "kg": ("kilogram", "kilograms"),
    "hr": ("hour", "hours"),
    "min": ("minute", "minutes"),
    "sec": ("second", "seconds"),
    "ml": ("millilitre", "millilitres"),
    "cm": ("centimetre", "centimetres"),
    "mm": ("millimetre", "millimetres"),
    "gm": ("gram", "grams"),
}

ORDINAL = re.compile(r"(?<![\w.])(\d{1,4})(st|nd|rd|th)\b", re.IGNORECASE)
RANGE = re.compile(r"(?<![\w/.-])(\d{1,4})\s?[-\u2013]\s?(\d{1,4})(?![\w/-]|\.\d)")
NUMBER = re.compile(
    rf"(?<![{_NOT_NUM_EDGE}.,/:+-])(\d{{1,3}}(?:,\d{{2,3}})+|\d+)(\.\d+)?"
    rf"(?![{_NOT_NUM_EDGE}/:]|[.,]\d)"
)
# The next word is in an Indian script (Devanagari to Malayalam).
_NATIVE_WORD_NEXT = re.compile(r"\s+[\u0900-\u0D7F]")
_YEAR_CUE = re.compile(
    r"\b(?:in|since|year|of|by|until|till|from|to|before|after|during)\s*$", re.IGNORECASE
)

# Abbreviations in English letters, expanded in every language (they turn up in Hindi and
# Telugu replies too). Those that can end a sentence ("... etc.") keep its full stop there.
_TITLES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bDr\.(?=\s*[A-Z])"), "Doctor"),
    (re.compile(r"\bMrs\.(?=\s*[A-Z])"), "Missus"),
    (re.compile(r"\bMr\.(?=\s*[A-Z])"), "Mister"),
    (re.compile(r"\b[Nn]os\.(?=\s*\d)"), "numbers"),
    (re.compile(r"\b[Nn]o\.(?=\s*\d)"), "number"),
]
_ABBREVIATIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bPvt\.?\s?Ltd\b\.?"), "Private Limited"),
    (re.compile(r"\bapprox\."), "approximately"),
    (re.compile(r"\betc\."), "et cetera"),
    (re.compile(r"\be\.g\."), "for example"),
    (re.compile(r"\bi\.e\."), "that is"),
    (re.compile(r"\bvs\.?(?=\s)"), "versus"),
    (re.compile(r"\bLtd\b\.?"), "Limited"),
    (re.compile(r"\bPvt\b\.?"), "Private"),
    (re.compile(r"\bGovt\b\.?"), "Government"),
    (re.compile(r"\bDept\b\.?"), "Department"),
    (re.compile(r"\bRd\."), "Road"),
    (re.compile(r"\bApt\."), "Apartment"),
    (re.compile(r"\bOpp\."), "Opposite"),
]
_ABBREVIATIONS_EN: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<=\s)&(?=\s)"), "and"),
    (re.compile(r"(?<!\S)#\s?(?=\d)"), "number "),
]


def _ends_sentence(match: re.Match[str]) -> bool:
    """True when the text after `match` starts a new sentence (or there is none)."""
    rest = match.string[match.end() :]
    stripped = rest.lstrip(" ")
    return not stripped or stripped[0].isupper() or stripped[0] == "\n"


class Normalizer:
    """Applies the rules to one piece of text. Not shared between threads (it counts)."""

    def __init__(
        self, language: str, protected: Protected, *, english_numbers: bool = False
    ) -> None:
        self.language = language
        self.english = language == ENGLISH
        # Numbers as English words: always in English text, and in Hindi/Telugu when asked.
        self.num_en = self.english or english_numbers
        self.protected = protected
        self.count = 0

    def _sub(self, pattern: re.Pattern[str], fn: Callable[[re.Match[str]], str], text: str) -> str:
        def wrapped(m: re.Match[str]) -> str:
            out = fn(m)
            if out != m.group(0):
                self.count += 1
            return out

        return pattern.sub(wrapped, text)

    # ---- money

    def _money(
        self, amount: str, scale: str | None, unit: tuple[str, str], sub: tuple[str, str]
    ) -> str:
        scale_word = _SCALE_WORDS.get((scale or "").lower())
        if scale_word:
            return f"{decimal_to_words(amount)} {scale_word} {unit[1]}"
        whole, _, frac = amount.replace(",", "").partition(".")
        n = int(whole)
        words = f"{number_to_words(n)} {unit[0] if n == 1 else unit[1]}"
        cents = int(frac.ljust(2, "0")) if frac else 0
        if cents:
            words += f" and {number_to_words(cents)} {sub[0] if cents == 1 else sub[1]}"
        return words

    def _rupees(self, m: re.Match[str]) -> str:
        amount, scale = m.group(1), m.group(2)
        if self.english:
            return self._money(amount, scale, ("rupee", "rupees"), ("paisa", "paise"))
        native = RUPEES.get(self.language, "rupees")
        if self.num_en:  # "five thousand రూపాయలు", "two lakh रुपये"
            scale_word = _SCALE_WORDS.get((scale or "").lower())
            if not scale_word and self._small(amount):
                return f"{amount} {native}"  # "50 రూపాయలు", read natively
            words = decimal_to_words(amount)
            return f"{words} {scale_word} {native}" if scale_word else f"{words} {native}"
        return f"{amount}{f' {scale}' if scale else ''} {native}"

    @staticmethod
    def _small(number: str) -> bool:
        """A whole number that is said natively beside a native word."""
        return number.isdigit() and int(number) <= NATIVE_MAX

    def _dollars(self, m: re.Match[str]) -> str:
        if not self.num_en:
            return m.group(0)
        return self._money(m.group(1), m.group(2), ("dollar", "dollars"), ("cent", "cents"))

    def _percent(self, m: re.Match[str]) -> str:
        if self.english:
            return f"{decimal_to_words(m.group(1))} percent"
        english = self.num_en and not self._small(m.group(1))
        number = decimal_to_words(m.group(1)) if english else m.group(1)
        return f"{number} {PERCENT.get(self.language, 'percent')}"

    # ---- ranges

    def _money_range(self, m: re.Match[str]) -> str:
        mark, low, low_scale, mark_2, high, high_scale = m.groups()
        rising = float(high.replace(",", "")) > float(low.replace(",", ""))
        if not (mark_2 or high_scale or rising):
            return m.group(0)  # "₹500 - 2 visits" is no range
        to = TO.get(self.language, "to")
        return f"{low}{low_scale or ''} {to} {mark_2 or mark}{high}{high_scale or ''}"

    def _ranges(self, text: str) -> str:
        text = self._sub(MONEY_RANGE, self._money_range, text)
        to = TO.get(self.language, "to")
        text = self._sub(PERCENT_RANGE, lambda m: f"{m.group(1)} {to} ", text)
        text = self._sub(TIME_RANGE, lambda m: f"{m.group(1) or m.group(2)} to ", text)
        return self._sub(DATE_RANGE, lambda m: f"{m.group(1)} to ", text)

    # ---- dates and times (as English words when numbers are spoken in English)

    @staticmethod
    def _date(day: int, month: str, year: str | None, *, month_first: bool = False) -> str | None:
        if not 1 <= day <= 31:
            return None
        spoken = f"{month} {ordinal_words(day)}" if month_first else f"{ordinal_words(day)} {month}"
        if year:
            y = int(year)
            spoken += f" {year_words(2000 + y if len(year) == 2 else y)}"
        return spoken

    def _date_day_month(self, m: re.Match[str]) -> str:
        return self._date(int(m.group(1)), _month_name(m.group(2)), m.group(3)) or m.group(0)

    def _date_month_day(self, m: re.Match[str]) -> str:
        month = _month_name(m.group(1))
        return self._date(int(m.group(2)), month, m.group(3), month_first=True) or m.group(0)

    def _date_numeric(self, m: re.Match[str]) -> str:
        day, month = int(m.group(1)), int(m.group(3))
        if not 1 <= month <= 12:
            return m.group(0)
        return self._date(day, MONTH_NAMES[month - 1], m.group(4)) or m.group(0)

    def _date_iso(self, m: re.Match[str]) -> str:
        month = int(m.group(2))
        if not 1 <= month <= 12:
            return m.group(0)
        return self._date(int(m.group(3)), MONTH_NAMES[month - 1], m.group(1)) or m.group(0)

    @staticmethod
    def _clock(hour: int, minute: int, ampm: str | None) -> str:
        if ampm is None and hour > 12:
            hour, ampm = hour - 12, "PM"
        elif ampm is None and hour == 0:
            hour, ampm = 12, "AM"
        words = number_to_words(hour)
        if minute == 0:
            words += "" if ampm else " o'clock"
        elif minute < 10:
            words += f" oh {ONES[minute]}"
        else:
            words += f" {number_to_words(minute)}"
        return f"{words} {ampm}" if ampm else words

    def _time_ampm(self, m: re.Match[str]) -> str:
        hour = int(m.group(1))
        if not self.num_en or not 1 <= hour <= 12:
            return m.group(0)
        spoken = self._clock(hour, int(m.group(2) or 0), f"{m.group(3).upper()}M")
        # "at 5 p.m." ending the sentence keeps its full stop.
        return spoken + ("." if m.group(4) and _ends_sentence(m) else "")

    def _time_24h(self, m: re.Match[str]) -> str:
        if not self.num_en:
            return m.group(0)
        return self._clock(int(m.group(1)), int(m.group(2)), None)

    # ---- digits that must stay exact

    def _digit_groups(self, *groups: str | None) -> str:
        parts = [re.sub(r"\D", "", g) for g in groups if g and re.sub(r"\D", "", g)]
        if self.num_en:
            return ", ".join(digits_to_words(p) for p in parts)
        return ", ".join(" ".join(p) for p in parts)

    def _mobile(self, m: re.Match[str]) -> str:
        spoken = self._digit_groups(m.group(1), m.group(2), m.group(3))
        plus = self.num_en and (m.group(1) or "").startswith("+")
        return f"plus {spoken}" if plus else spoken

    def _phone(self, m: re.Match[str]) -> str:
        return self._digit_groups(*m.groups())

    def _code(self, m: re.Match[str]) -> str:
        return m.group(1) + self._digit_groups(m.group(2))

    # ---- English words around numbers

    def _unit(self, m: re.Match[str]) -> str:
        key = re.sub(r"[\s.]", "", m.group(2).lower())
        words = _UNIT_WORDS.get(key) or _UNIT_WORDS.get(key.removesuffix("s"))
        if not words:
            return m.group(0)
        return f"{m.group(1)} {words[0] if m.group(1) == '1' else words[1]}"

    def _ordinal(self, m: re.Match[str]) -> str:
        return ordinal_words(int(m.group(1)))

    def _range(self, m: re.Match[str]) -> str:
        return f"{m.group(1)} to {m.group(2)}"

    def _number(self, m: re.Match[str]) -> str:
        whole, frac = m.group(1), m.group(2) or ""
        plain = whole.replace(",", "")
        if len(plain) > 1 and plain.startswith("0"):
            return digits_to_words(plain) + (f" point {digits_to_words(frac[1:])}" if frac else "")
        value = int(plain)
        native_next = not self.english and _NATIVE_WORD_NEXT.match(m.string, m.end())
        if native_next and self._small(whole + frac):
            return m.group(0)  # "3 గంటలకు": Sarvam reads "మూడు గంటలకు"
        if value >= MAX_WORDS:
            return digits_to_words(plain)
        if not frac and "," not in whole and 1100 <= value <= 2099:
            before = m.string[: m.start()]
            if _YEAR_CUE.search(before):
                return year_words(value)
        return decimal_to_words(whole + frac)

    # ---- run

    def _abbreviations(self, text: str) -> str:
        for pattern, plain in _TITLES + (_ABBREVIATIONS_EN if self.english else []):

            def replace(_m: re.Match[str], plain: str = plain) -> str:
                return plain

            text = self._sub(pattern, replace, text)
        for pattern, word in _ABBREVIATIONS:

            def expand(m: re.Match[str], word: str = word) -> str:
                dotted = m.group(0).endswith(".")
                return word + ("." if dotted and _ends_sentence(m) else "")

            text = self._sub(pattern, expand, text)
        return text

    def _native_dates(self, text: str) -> str:
        """ "30th December" -> "డిసెంబర్ 30" (Telugu), "30 दिसंबर" (Hindi), digits kept."""
        months = NATIVE_MONTHS[self.language]

        def say(day: str, month: str) -> str:
            name = months[MONTH_NAMES.index(_month_name(month))]
            return f"{name} {day}" if self.language == "te-IN" else f"{day} {name}"

        # With a year, or as a range, the English way below still applies.
        text = self._sub(
            DATE_DAY_MONTH,
            lambda m: m.group(0) if m.group(3) else say(m.group(1), m.group(2)),
            text,
        )
        text = self._sub(
            DATE_MONTH_DAY,
            lambda m: m.group(0) if m.group(3) else say(m.group(2), m.group(1)),
            text,
        )
        names = "|".join(months)
        return self.protected.protect(
            re.compile(rf"(?:{names}) \d{{1,2}}(?!\d)|(?<![\d.,/-])\d{{1,2}} (?:{names})"), text
        )

    def run(self, text: str) -> str:
        if self.num_en:
            text = self._ranges(text)
        if self.num_en and not self.english:
            text = native_numbers(text, self.language, self._sub)
        text = self._sub(CURRENCY_PREFIX, self._rupees, text)
        text = self._sub(CURRENCY_SUFFIX, self._rupees, text)
        text = self._sub(DOLLARS, self._dollars, text)
        if self.language in NATIVE_MONTHS:
            text = self._native_dates(text)
        if self.num_en:
            text = self._sub(DATE_ISO, self._date_iso, text)
            text = self._sub(DATE_NUMERIC, self._date_numeric, text)
            text = self._sub(DATE_DAY_MONTH, self._date_day_month, text)
            text = self._sub(DATE_MONTH_DAY, self._date_month_day, text)
        text = self._sub(TIME_AMPM, self._time_ampm, text)
        text = self._sub(TIME_24H, self._time_24h, text)
        text = self._sub(PERCENTAGE, self._percent, text)
        text = self._sub(PHONE_MOBILE, self._mobile, text)
        text = self._sub(PHONE_TOLL_FREE, self._phone, text)
        text = self._sub(PHONE_LANDLINE, self._phone, text)
        text = self._sub(CODE_AFTER_KEYWORD, self._code, text)
        text = self._sub(LONG_DIGITS, self._phone, text)
        text = self._sub(ORDINAL, self._ordinal, text)
        text = self._abbreviations(text)
        if self.english:
            text = self._sub(UNIT, self._unit, text)
        text = self.protected.protect(IDENTIFIER, text)
        if self.num_en:
            text = self._sub(RANGE, self._range, text)
            text = self._sub(NUMBER, self._number, text)
        return text


def normalize(text: str, language: str, protected: Protected | None = None) -> tuple[str, int]:
    """Normalize `text` (spoken in `language`). Returns (text, number of changes). Links and
    identifiers are held in `protected`; pass your own to keep them held for later steps."""
    own = protected is None
    held = protected or Protected()
    if own:
        text = held.protect_links(text)
    normalizer = Normalizer(language, held)
    text = normalizer.run(text)
    if own:
        text = held.restore(text)
    return text, normalizer.count
