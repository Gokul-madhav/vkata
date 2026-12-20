"""Why a call never reached the person, in words for lists (calls page, instant leads)."""

from __future__ import annotations

from app.modules.calls.models import Call
from app.modules.calls.test_numbers import NOT_A_TEST_NUMBER
from app.modules.compliance.gate import MESSAGES


def why_not_called(call: Call | None) -> str:
    if call is None:
        return ""
    if call.status == "blocked_compliance":
        known = {r.value: m for r, m in MESSAGES.items()}
        return " ".join(known.get(code, code) for code in call.blocked_reasons)
    if call.status == "failed":
        message = str((call.error or {}).get("message") or "")
        return NOT_A_TEST_NUMBER if "DIAL_ALLOWLIST" in message else message
    return ""
