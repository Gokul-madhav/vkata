"""Per-call cost (calls/costs.py), with the usage of a real 148 s call (2026-12-02)."""

from __future__ import annotations

from decimal import Decimal as D

from app.core.settings import ApiSettings
from app.modules.calls.costs import UsageItem, call_cost

HAIKU = "anthropic:claude-haiku-5-5"
REAL = [
    UsageItem("call_seconds", D("146.7"), ""),
    UsageItem("stt_audio_seconds", D("136.8"), "sarvam:saaras:v4"),
    UsageItem("llm_input_tokens", D(38), HAIKU),
    UsageItem("llm_output_tokens", D(976), HAIKU),
    UsageItem("llm_cache_read_tokens", D(40880), HAIKU),
    UsageItem("tts_characters", D(1200), "sarvam:bulbul:v4-flash"),
    UsageItem("analysis_input_tokens", D(5128), "claude-sonnet-5-5"),
    UsageItem("analysis_output_tokens", D(1313), "claude-sonnet-5-5"),
]


def _settings(**update: object) -> ApiSettings:
    return ApiSettings().model_copy(update=update)


def test_real_call_every_line_and_total() -> None:
    c = call_cost(
        _settings(),
        provider_cost=D("0.01188"),
        provider_currency=None,
        billed_s=150,
        duration_s=148,
        usage=REAL,
    )
    amounts = {line.key: line.amount_inr for line in c.lines}
    assert amounts == {
        "telephony": D("1.0454"),  # $0.01188 x 88
        "stt": D("1.1172"),  # 136.8 s / 60 x 0.49
        "llm": D("0.0793"),  # (38x0.10 + 40880x0.01 + 976x0.50) / 1M x 88
        "tts": D("2.4000"),  # 1.2 x 2.00
        "analysis": D("2.0580"),  # (5128x2 + 1313x10) / 1M x 88
        "hosting": D("1.0689"),  # 148/60 x 3900/9000
    }
    assert c.total_inr == D("7.77") and c.total_usd == D("0.0883")
    assert c.per_minute_inr == D("3.15")
    assert {line.key: line.basis for line in c.lines}["telephony"] == "billed"
    assert not c.notes


def test_provider_charge_missing_uses_list_price_in_30s_pulses() -> None:
    c = call_cost(
        _settings(),
        provider_cost=None,
        provider_currency=None,
        billed_s=61,
        duration_s=61,
        usage=[],
    )
    phone = c.lines[0]
    assert phone.basis == "estimate" and phone.amount_inr == D("0.5700")  # 3 pulses = 1.5 min


def test_inr_charge_is_not_converted_and_fx_is_configurable() -> None:
    c = call_cost(
        _settings(cost_usd_inr=D(80)),
        provider_cost=D("0.95"),
        provider_currency="INR",
        billed_s=150,
        duration_s=148,
        usage=REAL[:1],
    )
    assert c.lines[0].amount_inr == D("0.9500") and c.usd_inr == D(80)


def test_unknown_model_is_reported_not_guessed() -> None:
    usage = [UsageItem("llm_output_tokens", D(1000), "anthropic:claude-mystery")]
    c = call_cost(
        _settings(),
        provider_cost=None,
        provider_currency=None,
        billed_s=None,
        duration_s=None,
        usage=usage,
    )
    assert c.lines[0].basis == "unpriced" and c.lines[0].amount_inr == 0
    assert "claude-mystery" in c.notes[0]


def test_sarvam_llm_priced_in_rupees_and_hosting_can_be_off() -> None:
    usage = [UsageItem("llm_output_tokens", D(1_000_000), "sarvam:sarvam-105b")]
    c = call_cost(
        _settings(cost_infra_minutes_month=0),
        provider_cost=None,
        provider_currency=None,
        billed_s=None,
        duration_s=60,
        usage=usage,
    )
    assert [(line.key, line.amount_inr) for line in c.lines] == [("llm", D("25.0000"))]
