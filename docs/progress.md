# Progress

| Phase | Name | Status | Date | Notes |
|---|---|---|---|---|
| 0 | Discovery and architecture | ✅ Delivered | 2026-11-25 | Decisions still open: D1–D6, D8, D10–D12 (risks.md) |
| 0.5 | Plivo + Pipecat voice spike | ✅ Accepted by you (no real PSTN call yet) | 2026-11-29 | [ADR 0001](decisions/0001-voice-vendors.md): Sarvam STT + Bulbul v4-flash + Claude Haiku 5.5. p50 1.85 s, **target 1.0 s missed** |
| 1 | Foundation | ✅ Built and verified locally | 2026-11-29 | [ADR 0004](decisions/0004-phase1-foundation-tooling.md). CI not yet run on GitHub (no commits/remote) |
| 2 | Auth and multi-tenancy | ✅ Approved by you | 2026-11-29 | [ADR 0005](decisions/0005-auth-and-tenancy.md). Console email only; not yet tested by eye in a browser |
| 3 | Agents and knowledge | ✅ Approved by you | 2026-11-29 | [ADR 0006](decisions/0006-agents-and-knowledge.md). Embeddings use `OPENAI_API_KEY` |
| 4 | Contacts, compliance, campaigns | ✅ Approved by you | 2026-11-30 | [ADR 0007](decisions/0007-contacts-compliance-campaigns.md). FakeProvider only; promotional calls blocked until a DND lookup exists |
| 5 | Telephony (Plivo) | ✅ Done: real PSTN calls verified | 2026-12-02 | [ADR 0002](decisions/0002-plivo.md): signed callbacks, state machine, billing (30 s pulses, no currency field). Recording verified with simulated callbacks only |
| 6 | Voice engine (production) | ✅ Done: real phone conversation verified | 2026-12-02 | Transcript, tools, follow-up, usage stored. Latency p50 **1.74 s** (target 1.0 s still missed, [ADR 0001](decisions/0001-voice-vendors.md)) |
| 7 | Call intelligence | ✅ Built; real call analysed | 2026-12-02 | [ADR 0008](decisions/0008-call-intelligence.md). Structured-output analysis, corrections, follow-up rules, dataset + eval script. Runs on **Sonnet 5.5** here: Opus 5.5 is blocked by a 0 RPM workspace limit |
| 8 | Dashboard and analytics | ✅ Built; checked on real data | 2026-12-02 | [ADR 0009](decisions/0009-dashboard-and-analytics.md). Overview, Analytics, call history filters, synced transcript, follow-ups + callbacks, live campaign WebSocket |
| 9 | Usage, billing, first integration | ✅ Built; checked on real data | 2026-12-02 | [ADR 0010](decisions/0010-usage-billing-integrations.md). Plans + limits, usage totals, signed webhooks with retries/replay, Google Sheets. Razorpay waits for approval |
| — | Local release gate | ✅ Done, with open points; final version loaded on the local app | 2026-12-24 | [local-release-report.md](local-release-report.md): go for a small supervised pilot once the owner's list is done. Reply time 1.30 s (target 1.0 s); a spoken call through a voice-engine restart not tested |
| 10 | Hardening and AWS | 🟠 Hardening done; deployment files ready and rehearsed locally, **nothing created on AWS** | 2026-12-23 | One-server pilot, [ADR 0003](decisions/0003-pilot-single-server.md); steps in [runbooks/deploy.md](runbooks/deploy.md). Needs your AWS account, domain and yes to the monthly cost |
| 11 | Benchmark audit + new UI shell | ✅ New web app in use (your go-ahead, 2026-12-23). Gap table (Step 1) still waiting for your approval | 2026-12-23 | [gap-analysis.md](benchmark/gap-analysis.md). Prompts: [PHASE_PROMPTS_UI_AND_PERFORMANCE.md](PHASE_PROMPTS_UI_AND_PERFORMANCE.md) |
| 12 | Feature parity (+ surpass) | Not started | — | |
| 13 | Tone and performance engine | Not started | — | Tone analysis OFF by default until legal position confirmed |
| 14 | Tone and performance screens + coaching | Not started | — | |
| 15 | Switch to new UI + deploy app.vakta | 🟠 Switch done: the new app is the only website, the old one is a backup (`make web-legacy`). Going online waits for Phase 10 | 2026-12-23 | [switch-checklist.md](ui/switch-checklist.md) |

Detailed per-phase logs: [progress-log.md](progress-log.md) (read only when needed).
