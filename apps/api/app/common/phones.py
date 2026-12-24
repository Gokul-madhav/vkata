"""Indian phone numbers: parse to E.164, classify the calling-number series, mask for logs.

Contacts must be valid Indian numbers (+91, mobile or fixed line): calls are India to India
only (media anchoring, compliance.md J3). Org calling numbers are classified by TRAI series
(compliance.md section C): the special commercial series are recognised by their prefix, because
`phonenumbers` does not know them as regular numbers.
"""

from __future__ import annotations

import re
from typing import Literal

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberType

Series = Literal["140", "1600", "1601", "landline", "other"]

_DIGITS = re.compile(r"\D+")


class InvalidPhone(ValueError):
    """The value is not a valid Indian phone number (message is user-facing)."""


def _why_not_valid(value: str) -> str:
    """What is wrong with a number that is not a valid Indian one, for the person who typed it."""
    digits = _DIGITS.sub("", value)
    own = digits
    if digits.startswith("91") and len(digits) >= 12:
        own = digits[2:]
    elif digits.startswith("0"):
        own = digits[1:]
    if len(own) != 10:
        prefix = digits[: len(digits) - len(own)]
        after = f" after the {'+91' if prefix == '91' else prefix}" if prefix else ""
        many = "digit" if len(own) == 1 else "digits"
        return f"This number has {len(own)} {many}{after}. An Indian mobile number has 10."
    if own[0] not in "6789":
        return "Not a valid Indian phone number. A mobile number starts with 6, 7, 8 or 9."
    return "Not a valid Indian phone number. Check the digits."


def normalize_in(raw: str) -> str:
    """Parse a contact's number (any common Indian format) to E.164, or raise InvalidPhone."""
    value = (raw or "").strip()
    if not value:
        raise InvalidPhone("Phone number is empty.")
    if len(value) > 32:
        raise InvalidPhone("Phone number is too long.")
    try:
        parsed = phonenumbers.parse(value, "IN")
    except NumberParseException as e:
        only_number = _DIGITS.search(value) is None and not value.startswith("+")
        raise InvalidPhone(_why_not_valid(value) if only_number else "Not a phone number.") from e
    if parsed.country_code != 91:
        raise InvalidPhone("Only Indian (+91) numbers can be called.")
    if not phonenumbers.is_valid_number(parsed):
        raise InvalidPhone(_why_not_valid(value))
    kind = phonenumbers.number_type(parsed)
    if kind not in (
        PhoneNumberType.MOBILE,
        PhoneNumberType.FIXED_LINE,
        PhoneNumberType.FIXED_LINE_OR_MOBILE,
    ):
        raise InvalidPhone("Only Indian mobile and landline numbers can be called.")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def classify_calling_number(raw: str) -> tuple[str, Series]:
    """E.164 form and TRAI series of an org's calling number (CLI).

    140xxxxxxx is promotional; 1600xxxxxx BFSI/government service; 1601xxxxxx other-sector
    service; an Indian fixed line is `landline`; anything else (mobile, foreign) is `other`."""
    digits = _DIGITS.sub("", raw or "")
    national = digits[2:] if digits.startswith("91") and len(digits) == 12 else digits
    national = national.removeprefix("0") if len(national) == 11 else national
    if len(national) == 10:
        for prefix in ("1600", "1601"):
            if national.startswith(prefix):
                return f"+91{national}", prefix
        if national.startswith("140"):
            return f"+91{national}", "140"
    try:
        parsed = phonenumbers.parse(raw, "IN")
    except NumberParseException as e:
        raise InvalidPhone("Not a phone number.") from e
    if not phonenumbers.is_valid_number(parsed):
        raise InvalidPhone("Not a valid phone number.")
    e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    if parsed.country_code == 91 and phonenumbers.number_type(parsed) == PhoneNumberType.FIXED_LINE:
        return e164, "landline"
    return e164, "other"


def mask(e164: str | None) -> str:
    """For logs and audit: keep the country code and the last 4 digits."""
    if not e164:
        return ""
    return f"{e164[:3]}{'*' * max(0, len(e164) - 7)}{e164[-4:]}"
