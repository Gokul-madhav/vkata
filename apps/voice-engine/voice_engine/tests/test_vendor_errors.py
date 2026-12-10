"""Vendor account problems (empty balance) are recognised and named."""

from __future__ import annotations

import pytest

from voice_engine.conversation.vendor_errors import (
    END_REASON,
    credits_detail,
    credits_exhausted,
    vendor_of,
)

SARVAM = (
    "TTS Error: Credits exhausted. Add credits in the API Dashboard. "
    "(request ID: 20261209_8e7059e5-fbcf-4f86-ac1c-e69e16e40384)"
)


@pytest.mark.parametrize(
    "message",
    [
        SARVAM,  # the exact text Sarvam sent on 2026-12-09
        "credits have been exhausted",
        "Insufficient balance on account",
        "HTTP 402 Payment Required",
        "You are out of credits",
    ],
)
def test_credit_problems_are_recognised(message: str) -> None:
    assert credits_exhausted(message)


@pytest.mark.parametrize(
    "message",
    [
        "TTS context abc completed with no audio",
        "connection closed by server",
        "Rate limit exceeded",  # temporary: not a billing problem
        "Request 4021 failed",
        "",
    ],
)
def test_other_errors_are_not_credit_problems(message: str) -> None:
    assert not credits_exhausted(message)


def test_vendor_and_detail() -> None:
    assert END_REASON == "vendor_credits"
    assert vendor_of("SarvamTTSService#0") == "Sarvam"
    assert vendor_of("SarvamSTTService#0") == "Sarvam"
    assert credits_detail("SarvamTTSService#0") == (
        "Sarvam credits exhausted: add credits in the Sarvam dashboard, then call again"
    )
    assert credits_detail("SomeTTS#0").startswith("A voice provider's account")
    assert len(credits_detail("SarvamSTTService#0")) <= 300  # the api's detail limit
