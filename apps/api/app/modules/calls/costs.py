"""What one call cost us, line by line, in rupees.

Inputs are what vkata already stores: the provider's own charge on the call row, and the usage
rows (speech-to-text seconds, LLM tokens, voice characters, analysis tokens). Each is priced
with the list prices below. Hosting has no per-call bill, so it is a rough share: the monthly
server + phone-number cost spread over the minutes expected in a month.

Everything except the provider's charge is an ESTIMATE at list price: vendor discounts, taxes
(GST), free tiers and exchange-rate moves are not included. Prices change: re-check the
sources and update the dates when they do.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.core.settings import ApiSettings

D = Decimal
MILLION = D(1_000_000)

# ---- list prices (checked 2026-12-02) ------------------------------------------------------

# Plivo India, outbound from an Indian number: ₹0.38/min, 30-second pulses, number rental
# ₹200/month (plivo.com/voice/pricing/in). The hangup callback's TotalCost has no currency
# field; on this account it is US dollars (150 billed s -> 0.01188, ≈ $0.00475/min).
TELEPHONY_INR_PER_MIN = D("0.38")
TELEPHONY_PULSE_S = 30

# Sarvam (sarvam.ai/api-pricing): STT ₹0.49/min (real-time = batch); Bulbul TTS per 1,000
# characters: v4-flash ₹2.00, v3 ₹3.00.
STT_INR_PER_MIN = {"saaras": D("0.49"), "saarika": D("0.49")}
TTS_INR_PER_1K = {"bulbul:v4-flash": D("2.00"), "bulbul:v3": D("3.00")}
TTS_DEFAULT_INR_PER_1K = D("3.00")  # unknown voice model: the dearer Bulbul price


@dataclass(frozen=True)
class TokenPrice:
    """Per million tokens."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    currency: Literal["USD", "INR"] = "USD"


# Claude: Anthropic list prices (claude-api reference, cached 2026-11-03). Haiku 5.5's cache
# read price isn't listed there; 10% of input is assumed (Anthropic's usual cache-read rate).
# Sarvam 105B: ₹10 / ₹25 / ₹0.25 per 1M (introductory, sarvam.ai/api-pricing).
LLM_PRICES: dict[str, TokenPrice] = {
    "claude-haiku-5-5": TokenPrice(D("0.10"), D("0.50"), D("0.01")),
    "claude-sonnet-5-5": TokenPrice(D("2.00"), D("10.00"), D("0.10")),
    "claude-opus-5-5": TokenPrice(D("4.00"), D("20.00"), D("0.20")),
    "sarvam-105b": TokenPrice(D("10.00"), D("25.00"), D("0.25"), "INR"),
}

Basis = Literal["billed", "estimate", "share", "unpriced"]


@dataclass
class CostLine:
    key: str
    label: str
    detail: str  # quantity and rate, in words
    amount_inr: Decimal
    basis: Basis


@dataclass
class CallCost:
    lines: list[CostLine] = field(default_factory=list)
    total_inr: Decimal = field(default_factory=Decimal)
    total_usd: Decimal = field(default_factory=Decimal)
    per_minute_inr: Decimal | None = None
    usd_inr: Decimal = field(default_factory=Decimal)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class UsageItem:
    metric: str
    quantity: Decimal
    source: str


def _r(x: Decimal, places: str = "0.01") -> Decimal:
    return x.quantize(D(places), rounding=ROUND_HALF_UP)


def _model(source: str) -> str:
    """'anthropic:claude-haiku-5-5' -> 'claude-haiku-5-5'; 'sarvam:sarvam-105b' -> 'sarvam-105b'."""
    provider, sep, rest = source.partition(":")
    return rest if sep and provider in ("anthropic", "sarvam", "openai") else source


def _inr(amount: Decimal, currency: str, usd_inr: Decimal) -> Decimal:
    return amount * usd_inr if currency == "USD" else amount


def _fmt(n: Decimal) -> str:
    return f"{int(n):,}" if n == n.to_integral_value() else f"{n:,.1f}"


def _telephony(
    cost: Decimal | None, currency: str | None, billed_s: int | None, s: ApiSettings
) -> CostLine | None:
    if cost is not None:
        cur = (currency or s.cost_provider_currency).upper()
        inr = _inr(cost, cur, s.cost_usd_inr)
        detail = f"{cost} {cur} as charged by the provider"
        if billed_s:
            detail += f" for {billed_s} s billed"
        return CostLine("telephony", "Phone call (Plivo)", detail, inr, "billed")
    if billed_s:
        pulses = -(-billed_s // TELEPHONY_PULSE_S)
        minutes = D(pulses * TELEPHONY_PULSE_S) / 60
        return CostLine(
            "telephony",
            "Phone call (Plivo)",
            f"{billed_s} s billed x ₹{TELEPHONY_INR_PER_MIN}/min (no charge reported yet)",
            minutes * TELEPHONY_INR_PER_MIN,
            "estimate",
        )
    return None


def _llm_lines(
    prefix: str, label: str, usage: dict[str, UsageItem], s: ApiSettings, notes: list[str]
) -> list[CostLine]:
    inp, out = usage.get(f"{prefix}_input_tokens"), usage.get(f"{prefix}_output_tokens")
    cache = usage.get(f"{prefix}_cache_read_tokens")
    if not (inp or out or cache):
        return []
    source = next(u.source for u in (inp, out, cache) if u is not None)
    model = _model(source)
    price = LLM_PRICES.get(model)
    parts = [
        (inp, "input", "input"),
        (cache, "cache_read", "cached input"),
        (out, "output", "output"),
    ]
    if price is None:
        notes.append(f"No price for model {model!r}: its tokens are not counted.")
        return [CostLine(prefix, label, f"{model}: price unknown", D(0), "unpriced")]
    total, words = D(0), []
    for item, attr, name in parts:
        if item is None or not item.quantity:
            continue
        rate: Decimal = getattr(price, attr)
        total += item.quantity / MILLION * rate
        sym = "$" if price.currency == "USD" else "₹"
        words.append(f"{_fmt(item.quantity)} {name} x {sym}{rate}/M")
    inr = _inr(total, price.currency, s.cost_usd_inr)
    return [CostLine(prefix, f"{label} ({model})", ", ".join(words), inr, "estimate")]


def call_cost(
    s: ApiSettings,
    *,
    provider_cost: Decimal | None,
    provider_currency: str | None,
    billed_s: int | None,
    duration_s: int | None,
    usage: list[UsageItem],
) -> CallCost:
    by_metric = {u.metric: u for u in usage}
    out = CallCost(usd_inr=s.cost_usd_inr)
    if (line := _telephony(provider_cost, provider_currency, billed_s, s)) is not None:
        out.lines.append(line)

    if (stt := by_metric.get("stt_audio_seconds")) is not None and stt.quantity:
        model = _model(stt.source).split(":")[0]
        rate = STT_INR_PER_MIN.get(model)
        if rate is None:
            out.notes.append(f"No price for speech-to-text {stt.source!r}.")
            rate = max(STT_INR_PER_MIN.values())
        out.lines.append(
            CostLine(
                "stt",
                "Speech-to-text (Sarvam)",
                f"{_fmt(stt.quantity)} s of caller audio x ₹{rate}/min",
                stt.quantity / 60 * rate,
                "estimate",
            )
        )

    out.lines += _llm_lines("llm", "Conversation AI", by_metric, s, out.notes)

    if (tts := by_metric.get("tts_characters")) is not None and tts.quantity:
        rate = TTS_INR_PER_1K.get(_model(tts.source), TTS_DEFAULT_INR_PER_1K)
        out.lines.append(
            CostLine(
                "tts",
                "Voice / text-to-speech (Sarvam)",
                f"{_fmt(tts.quantity)} characters x ₹{rate} per 1,000",
                tts.quantity / 1000 * rate,
                "estimate",
            )
        )

    out.lines += _llm_lines("analysis", "Call analysis AI", by_metric, s, out.notes)

    talk_s = duration_s or billed_s or 0
    if talk_s and s.cost_infra_minutes_month > 0:
        per_min = s.cost_infra_inr_month / D(s.cost_infra_minutes_month)
        out.lines.append(
            CostLine(
                "hosting",
                "Hosting and phone number (share)",
                f"{talk_s} s x ₹{_r(per_min, '0.001')}/min "
                f"(₹{_fmt(s.cost_infra_inr_month)}/month over "
                f"{s.cost_infra_minutes_month:,} call minutes)",
                D(talk_s) / 60 * per_min,
                "share",
            )
        )

    for line in out.lines:
        line.amount_inr = _r(line.amount_inr, "0.0001")
    total = sum((line.amount_inr for line in out.lines), D(0))
    out.total_inr = _r(total)
    out.total_usd = _r(total / s.cost_usd_inr, "0.0001") if s.cost_usd_inr else D(0)
    if talk_s:
        out.per_minute_inr = _r(total / (D(talk_s) / 60))
    return out
