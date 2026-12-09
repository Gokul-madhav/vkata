# Risks, unknowns, and decisions

Status: Phase 0 · 2026-11-25. **D-items need your input.** Each has options and a recommendation.

## Decisions needed from you

| ID | Decision | Options | Recommendation |
|---|---|---|---|
| **D1** | **Plivo account for the spike**: do you have an India-region Plivo account with KYC done? | (a) Yes, use it · (b) Create one now (needs GST/CIN/Udyam) · (c) Start the spike with a non-India account (international route, non-Indian caller ID) | **(a/b)**. (c) gives unrepresentative latency and routing. KYC for landline numbers is typically about 5 minutes once documents are in |
| **D2** | **Number for test calls** | (a) Landline (080/022…) number, with calls framed as service-type tests to your own number · (b) Wait for 140 DLT (5–10 business days) | **(a)**. Calls to your own consenting number are not promotional. 140/DLT runs in parallel for later |
| **D3** | **STT/TTS candidates to pay for in the spike** | STT: Sarvam + Deepgram (+ Google Chirp fallback) · TTS: Sarvam Bulbul + ElevenLabs *or* Cartesia | **Sarvam + Deepgram STT; Sarvam + ElevenLabs TTS**, with ElevenLabs only if Telugu is confirmed in their docs at spike time, otherwise Cartesia or Google |
| **D4** | **LLM vendor(s)**: realtime conversation, post-call analysis, embeddings | (a) One major vendor for all three · (b) Mix (fast vendor for realtime, strongest for analysis) · (c) Sarvam LLM for realtime Indic | **(b)**, measured in the spike: choose the realtime model by first-token latency **and** Hindi/Telugu fluency. Tell me which vendor accounts you already have |
| **D5** | **Tenancy model with Plivo** | (a) One platform Plivo account; tenants' numbers rented under it, platform as Reseller with per-tenant KYC · (b) Plivo sub-account per tenant · (c) Tenant brings their own Plivo credentials | **(b)** if Plivo supports per-subaccount KYC/numbers in India (verify in Phase 5). It isolates complaints and suspensions per tenant, so one tenant's UCC strike cannot take the whole platform down (see R3). Design the data model to support it from day one |
| **D6** | **Promotional consent validity default** | 180 days · 90 days · tenant-defined | **180 days, platform-capped**, pending legal review (see compliance.md correction #1) |
| **D7** ✅ ngrok (ADR 0004) | **Tunnel tool** | cloudflared · ngrok | **cloudflared** (free stable named tunnel, needs a domain on Cloudflare). Do you have a domain? |
| **D8** | **IaC tool** | Terraform · CDK | **Terraform** (aws.md §3) |
| **D9** ✅ uv (ADR 0004) | **Python tooling** | uv · poetry | **uv workspaces** |
| **D10** | **Legal review**: who reviews compliance.md? | In-house · external counsel · later | **External telecom counsel before the first production campaign**. Engineering proceeds meanwhile with fail-closed defaults |
| **D12** | **Pilot hosting** ([ADR 0003](decisions/0003-pilot-single-server.md)) | (A) Single EC2 + Compose ≈ ₹3.7k/month · (B) Lean Fargate ≈ ₹10–12k · (C) Full Fargate ≈ ₹19.4k | **(A)** for the pilot, promote to Fargate on the triggers in aws.md §5 |
| **D11** | **Project/product name + domain** (used in configs, DNS, emails) | — | The repo folder is `vkata`. Confirm the product name |

## Risks

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| **R1** | Latency target (p50 < 1.0 s, p95 < 1.6 s) not met with Indic STT/TTS over 8 kHz telephony | Medium | High | Phase 0.5 measures before we build; tune VAD `stop_secs` and smart-turn; streaming LLM→TTS on sentence chunks; co-locate in Mumbai; pre-synthesised fillers |
| **R2** | Telugu / code-mixed STT accuracy is poor at 8 kHz μ-law | Medium-High | High | Benchmark μ-law vs L16 16k (if supported); vendor keyword boosting; fall back to Google Chirp; per-agent language config |
| **R3** | **Regulatory blast radius**: one tenant's UCC complaints suspend the shared Plivo account or compliance ID (15-day blocks, 1-year blacklisting) | Medium | **Critical** | D5 sub-accounts; strict gate; complaint handling; platform-admin monitoring; tenant onboarding review |
| **R4** | TRAI rules changed in 2026 (3rd Amendment) | High | High | **Read 2026-11-29** (compliance.md, ADR 0007): A2P declaration, series, DLT consent and 7-day service consent are enforced by the gate; no time window in the text. Open legal questions L1–L6 (ADR 0007) need counsel (D10) |
| **R5** | No verified DND lookup API | High | Medium | Confirmed 2026-11-29: the TCCCPR text gives senders no lookup; scrubbing is the operator's job (27(1)(a)). Promotional dials fail closed (`dnd_unverified`), so promotional campaigns can't call until Plivo/Tata DLT offer a route (ADR 0007 L4) |
| **R6** | Pipecat API churn (import paths, context classes; Sarvam realtime STT not yet released) | High | Low-Med | Pin versions; thin factory layer; upgrade deliberately with tests |
| **R7** | Plivo doc contradictions (`extraHeaders` separator, what the signature covers, L16 support) | Confirmed | Medium | Phase 5: single-key alphanumeric token, both separators parsed; our V3 port matches the SDK; hangup fields tolerated when missing. Still open: hangup payload and cost currency on a real call (ADR 0002 P1, P2) |
| **R8** | Plivo default limits (2 CPS, 50 concurrent) cap scale | Certain at the 10k/day scenario | Medium | Request increases early; the dispatcher respects limits; series-specific allocations |
| **R9** | Vendor cost higher than estimated (STT+TTS are about 66% of variable cost) | Medium | High | Real per-minute costs from the spike; TTS caching; cheaper tiers |
| **R10** | Voice-engine capacity per task unknown (VAD CPU) | Medium | Medium | Measure in Phase 0.5/10; ONNX Silero; autoscale on sessions |
| **R11** | Long calls cut by deploys or scale-in | Medium | Medium | Task scale-in protection; draining; long ALB deregistration |
| **R12** | LLM says something non-compliant (false claims, refuses to disclose AI) | Medium | High | Deterministic disclosure (not LLM-generated); guardrail prompt; tool-based end/opt-out; transcript review; eval set |
| **R13** | Analysis presented as truth | Medium | Medium | "AI estimate" labels, evidence quotes, corrections, accuracy tracking |
| **R14** | Data residency of STT/LLM/TTS vendors (audio leaves India?) | Medium | Medium-High | Check each vendor's processing region; prefer India-hosted (Sarvam); disclose in the privacy policy; legal review |
| **R15** | Windows dev machine: Pipecat/Silero/torch and Docker performance | Medium | Low | Run the spike and services in Docker (Linux) or WSL2; document in the README |

## Unknowns to resolve, by phase

| Phase | Unknown |
|---|---|
| 0.5 | L16 16k support; `extraHeaders` format; actual Plivo per-minute price and pulse; Sarvam vs Deepgram Telugu quality; ElevenLabs/Cartesia Telugu support; realtime LLM latency; capacity per vCPU |
| 4 | TRAI 3rd Amendment text: A2P/AI declaration, calling hours; DND scrubbing mechanism |
| 5 | Make Call idempotency; callback field names; signature coverage; sub-accounts; recording with Stream |
| 6 | Transfer-to-human while streaming |
| 9 | Razorpay subscriptions API |
