"""Vendor account problems (empty balance) are recognised and named."""

from __future__ import annotations

import pytest

from voice_engine.conversation.vendor_errors import (
    END_REASON,
    account_problem,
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
        "No credits available.",  # Sarvam, 2026-12-23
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


@pytest.mark.parametrize(
    ("processor", "message", "told"),
    [
        ("SarvamTTSService#0", SARVAM, "sarvam:credits"),
        ("SarvamSTTService#0", "server rejected WebSocket connection: HTTP 403", "sarvam:signin"),
        ("AnthropicLLMService#0", "401 authentication_error: invalid x-api-key", "claude:signin"),
        ("AnthropicLLMService#0", "Your credit balance is too low", "claude:credits"),
        ("AnthropicLLMService#0", "529 overloaded_error", None),
        ("SarvamTTSService#0", "Rate limit exceeded", None),
        ("SileroVAD#0", "401", None),
    ],
)
def test_the_operator_is_told_about_our_account(
    processor: str, message: str, told: str | None
) -> None:
    assert account_problem(processor, message) == told


def test_vendor_and_detail() -> None:
    assert END_REASON == "vendor_credits"
    assert vendor_of("SarvamTTSService#0") == "Sarvam"
    assert vendor_of("SarvamSTTService#0") == "Sarvam"
    assert credits_detail("SarvamTTSService#0") == (
        "Sarvam credits exhausted: add credits in the Sarvam dashboard, then call again"
    )
    assert credits_detail("SomeTTS#0").startswith("A voice provider's account")
    assert len(credits_detail("SarvamSTTService#0")) <= 300  # the api's detail limit
