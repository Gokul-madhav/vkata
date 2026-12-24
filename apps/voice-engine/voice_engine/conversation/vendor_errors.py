"""Recognising vendor account problems in pipeline errors (no audio is possible until fixed).

Sarvam reports an empty balance in-band as "Credits exhausted. Add credits in the API Dashboard."
Pipecat classifies that as an unknown, recoverable error, so the call would limp on in silence
while the TTS and STT keep reconnecting. The session ends such a call at once with the end reason
`vendor_credits`, so the call page says what is wrong instead of a vague `technical`.
"""

from __future__ import annotations

import re

END_REASON = "vendor_credits"
# Lower-case phrases of an exhausted or unpaid account (Sarvam's wording first).
_CREDITS = re.compile(
    r"credits? (?:are |have been )?exhausted|insufficient (?:credits?|balance|funds)"
    r"|out of credits?|no credits? (?:available|left)|insufficient[_ ]quota"
    r"|payment required|\b402\b"
)
_SIGNIN = re.compile(
    r"\b40[13]\b|unauthori[sz]ed|authentication|(?:invalid|incorrect).{0,12}api.?key"
)
_ALARMS = {"sarvam": "sarvam", "anthropic": "claude"}  # names in platform_admin/alarms.py
_VENDORS = {"sarvam": "Sarvam", "anthropic": "Anthropic", "openai": "OpenAI"}


def credits_exhausted(message: str) -> bool:
    return bool(_CREDITS.search(message.lower()))


def account_problem(processor: str, message: str) -> str | None:
    """What the api needs to alarm the operator ("sarvam:credits", "claude:signin"); None when
    the error is not about our account."""
    vendor = next((v for k, v in _ALARMS.items() if k in processor.lower()), None)
    if vendor is None:
        return None
    text = message.lower()
    if credits_exhausted(text) or "credit balance" in text:
        return f"{vendor}:credits"
    return f"{vendor}:signin" if _SIGNIN.search(text) else None


def vendor_of(processor: str) -> str:
    """The vendor's display name from a Pipecat processor name ("SarvamTTSService#0")."""
    name = processor.lower()
    return next((label for key, label in _VENDORS.items() if key in name), "A voice provider")


def credits_detail(processor: str) -> str:
    """The one-line reason sent to the api and shown to whoever reads the logs."""
    vendor = vendor_of(processor)
    if vendor == "A voice provider":
        return "A voice provider's account is out of credits: add credits, then call again"
    return f"{vendor} credits exhausted: add credits in the {vendor} dashboard, then call again"
