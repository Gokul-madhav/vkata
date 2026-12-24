"""Why a call never reached the person, in words for lists (calls page, instant leads)."""

from __future__ import annotations

from datetime import datetime

from app.modules.calls.models import Call
from app.modules.calls.test_numbers import NOT_A_TEST_NUMBER
from app.modules.compliance.gate import MESSAGES


def called_at(call: Call, due: datetime | None = None) -> datetime:
    """When this try was dialled, for lists and the call page. A retry is saved as soon as the
    call before it ends, long before it is made: while it waits this is when it is `due`."""
    if call.status == "queued":
        return max(call.queued_at, due or call.queued_at)
    return call.dispatched_at or call.ended_at or call.queued_at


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
