"""English number words the Indian way (thousand, lakh, crore), for the speech preparation layer.

Pure functions, no dependencies. Hindi and Telugu numbers are NOT spelt out here: Sarvam's own
preprocessing (always on for bulbul:v3 and v4-flash) reads digits in the voice's language far
more reliably than a hand-written word table would (see speech/normalize.py).
"""

from __future__ import annotations

ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
DIGITS = ONES[:10]

CRORE = 10_000_000
LAKH = 100_000
# Above this (one lakh crore) a number is read digit by digit: no caller needs it in words.
MAX_WORDS = 10**12

_ORDINAL_IRREGULAR = {
    "one": "first",
    "two": "second",
    "three": "third",
    "five": "fifth",
    "eight": "eighth",
    "nine": "ninth",
    "twelve": "twelfth",
}


def _below_100(n: int) -> str:
    if n < 20:
        return ONES[n]
    tens, ones = divmod(n, 10)
    return TENS[tens] + (f"-{ONES[ones]}" if ones else "")


def _below_1000(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(f"{ONES[hundreds]} hundred")
    if rest or not hundreds:
        parts.append(_below_100(rest))
    return " ".join(parts)


def number_to_words(n: int) -> str:
    """5000 -> "five thousand", 150000 -> "one lakh fifty thousand"."""
    if n < 0:
        return "minus " + number_to_words(-n)
    if n >= MAX_WORDS:
        return digits_to_words(str(n))
    if n < 1000:
        return _below_1000(n)
    parts = []
    crores, n = divmod(n, CRORE)
    lakhs, n = divmod(n, LAKH)
    thousands, n = divmod(n, 1000)
    if crores:
        parts.append(f"{number_to_words(crores)} crore")
    if lakhs:
        parts.append(f"{_below_100(lakhs)} lakh")
    if thousands:
        parts.append(f"{_below_100(thousands)} thousand")
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


def ordinal_words(n: int) -> str:
    """21 -> "twenty-first"."""
    words = number_to_words(n)
    head, sep, last = words.rpartition(" ")
    if "-" in last:
        head2, _, last = last.rpartition("-")
        head, sep = (f"{head} {head2}" if head else head2), "-"
    if last in _ORDINAL_IRREGULAR:
        last = _ORDINAL_IRREGULAR[last]
    elif last.endswith("y"):
        last = last[:-1] + "ieth"
    else:
        last += "th"
    return f"{head}{sep}{last}" if head else last


def year_words(year: int) -> str:
    """2026 -> "twenty twenty-six", 2005 -> "two thousand five", 1905 -> "nineteen oh five"."""
    if 2000 <= year <= 2009 or year % 1000 == 0:
        return number_to_words(year)
    if 1100 <= year <= 2099:
        high, low = divmod(year, 100)
        if low == 0:
            return f"{_below_100(high)} hundred"
        tail = f"oh {ONES[low]}" if low < 10 else _below_100(low)
        return f"{_below_100(high)} {tail}"
    return number_to_words(year)


def digits_to_words(digits: str) -> str:
    """ "98765" -> "nine eight seven six five" (only the digits are read)."""
    return " ".join(DIGITS[int(d)] for d in digits if d.isdigit())


def decimal_to_words(text: str) -> str:
    """ "12.5" -> "twelve point five", "1,50,000" -> "one lakh fifty thousand"."""
    whole, _, frac = text.replace(",", "").partition(".")
    words = number_to_words(int(whole or "0"))
    if frac:
        words += " point " + digits_to_words(frac)
    return words
