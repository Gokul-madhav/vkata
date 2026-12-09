# ADR 0001: Voice vendors (STT, TTS, realtime LLM)

Status: **Accepted for local development** · 2026-11-29 · decided from the Phase 0.5 spike (`spikes/plivo-pipecat/`). Revisit after the first real Plivo calls (see "Not yet verified").

## Decision

| Role | Default | Fallback / alternative | Why |
|---|---|---|---|
| STT | **Sarvam `saaras:v4`** streaming (Pipecat `SarvamSTTService`) | Deepgram (not benchmarked yet, no key) | Only vendor tested; good en/hi/te/te-en accuracy on synthetic and browser calls; final transcript 100–200 ms after VAD stop |
| TTS | **Sarvam `bulbul:v4-flash`**, female voice per language (`simran_en_conversation`, `ritu_hi_conversation`, `kavitha_te_conversation`) | Sarvam `bulbul:v3`; Cartesia/ElevenLabs not benchmarked (no keys) | First audio 200–450 ms; natural Indic voices; ₹2 per 1,000 characters (v3: ₹3) |
| Realtime LLM | **Claude Haiku 5.5** (`claude-haiku-5-5`), thinking disabled, effort low, prompt caching on | Sarvam 105B (works, slower: LLM stage 1.0–1.8 s); Claude Sonnet 5.5 (2–3 s in hi/te) | Steady 0.65–0.9 s to first token; follows persona and tool-use rules best; cheapest per minute |
| Turn detection | Silero VAD (`stop_secs` 0.2) + fixed speech timeout 0.4 s | Pipecat smart-turn (slower, ~+1 s in our runs) | Fastest; smart-turn worth re-testing on real phone audio |
| Audio format | μ-law 8 kHz (Plivo default) | L16 16 kHz (custom serializer in the spike, byte order unverified) | Only μ-law has been exercised end to end through the Plivo-compatible path |

All vendors sit behind the provider factories planned in `voice-engine.md`, so a switch is configuration, not code.

## Evidence (spike, 2026-11-29)

End of caller speech → first agent audio leaving our server (`UserBotLatencyObserver`), Claude Haiku 5.5, after prompt and thinking fixes:

| Path | Language | Turns | p50 | p95 |
|---|---|---|---|---|
| Synthetic Plivo-protocol caller (μ-law 8 kHz) | en | 9 | 2.27 s | 3.33 s |
| | hi | 4 | 1.75 s | 2.17 s |
| | te | 8 | 1.89 s | 3.00 s |
| | te-en | 12 | 1.70 s | 2.08 s |
| Browser call, real voice (16 kHz) | te | 8 | 1.85 s | 2.62 s |
| **All** | | 41 | **1.85 s** | **2.62 s** |

Typical breakdown: VAD stop 200 ms + STT final 100–200 ms + turn timeout ~280 ms + LLM first token 650–900 ms + first-sentence aggregation 50–400 ms + TTS first byte 200–450 ms. Full tables: `spikes/plivo-pipecat/results/summary_claude.md` (git-ignored).

Cost per connected minute (estimate, pay-as-you-go, ₹88/$): Plivo ₹0.38 + STT ₹0.49 + TTS ₹1.00 + Haiku ₹0.08 ≈ **₹1.95/min** (Sonnet ≈ ₹3.54, Opus ≈ ₹5.21). LLM token counts are estimated, not logged.

## Target not met

The Phase 0.5 target was p50 < 1.0 s, p95 < 1.6 s. Measured p50 is ~1.85 s. **R1 is confirmed.** The LLM first token (~0.75 s from India to the Anthropic API) and the fixed turn pause (~0.48 s VAD + timeout) dominate. Options carried into Phase 6, to measure there, not decided now:
1. Pre-synthesised short acknowledgements ("సరే", "okay") played at turn end while the LLM runs.
2. Shorter speech timeout (0.25–0.3 s) with smart-turn as a second opinion, re-tested on real phone audio.
3. Stream the first clause to TTS earlier (smaller aggregation unit).
4. Measure an India-hosted realtime LLM (Sarvam) again after their latency improves; keep Haiku as default meanwhile.

You accepted the voice quality ("the recordings look good", "not bad") and asked to proceed to Phase 1 on 2026-11-29.

## Real phone call (Phase 6, 2026-12-02)

One real PSTN call through Plivo (8 kHz μ-law), Kavya in Telugu with code-mixing, Sarvam `saaras:v4` → Claude Haiku 5.5 → Bulbul `v4-flash`, server in India (local), 7 caller turns:

| | p50 | max (≈p95 for n=7) |
|---|---|---|
| **Total, caller stops → first agent audio** | **1.74 s** | 2.21 s |
| VAD stop | 0.20 s | 0.20 s |
| STT final | 0.17 s | 0.19 s |
| Turn detection | 0.24 s | 0.30 s |
| LLM first token | **0.70 s** | 0.90 s |
| TTS first byte | 0.35 s | 0.59 s |

**The target (p50 < 1.0 s, p95 < 1.6 s) is still not met**; the real line is ~0.1 s better than the spike. The LLM first token is ~40 % of the wait; the end-of-turn pause (VAD + turn detection) ~25 %. Conversation quality was good: switched to Telugu on request, gave the 1BHK price range from knowledge, handled a budget upgrade, booked a site visit (follow-up task created), ended politely. One caller filler ("हूँ") was transcribed as Hindi. Sample is one call; repeat with 20+ calls at the local release gate. Latency options above remain open (none applied yet).

## Not yet verified

- ~~No real Plivo PSTN call yet~~ Done 2026-12-02 (above). Handset-side (mouth-to-ear) latency is still unmeasured: the numbers are server-side.
- Deepgram STT, Cartesia/ElevenLabs TTS: not benchmarked (no keys).
- L16 16 kHz with Plivo: byte order and support unverified.
- Barge-in tested only in the browser (headphones mode); not on a phone line.

## Learned in the spike, carried into the design

- Disclosure is fixed TTS text, not LLM output, and is not interruptible.
- Persona prompts must forbid stage directions ("mock-hurt" was spoken aloud), stacked questions and city/region bias in style notes; one question per reply.
- Speakerphone echo produced false user turns ("ఆ"); the browser test path mutes the mic during and 0.5 s after agent audio. Phone calls rely on carrier/handset echo cancellation, to be checked on real calls.
- Form data from a website (lead name, area) is untrusted and is quoted to the LLM as data.

## Sources checked

- Pipecat 1.17.0 source in the spike container (services `sarvam`, `anthropic`; `AudioBufferProcessor`; `AnthropicLLMService.ThinkingConfig` supports `disabled`), 2026-11-29.
- Claude API reference bundled with Claude Code (`claude-api` skill): Haiku 5.5 accepts `thinking: {type: "disabled"}` at effort high or below; pricing $0.10/$0.50 per M tokens, 2026-11-29.
- Sarvam pricing page and Plivo India voice pricing: see `0000-phase0-verification-log.md` and the cost artifact, 2026-11-29.
