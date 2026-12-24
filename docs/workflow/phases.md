## 14. Build phases: what is done and what is next

The project is built **phase by phase**; each phase is finished and verified before the next.

| Phase | Name | Status |
|---|---|---|
| 0 | Discovery and architecture | ✅ Done |
| 0.5 | Voice spike (choose vendors) | ✅ Done: Sarvam + Claude Haiku chosen |
| 1 | Foundation (Docker, CI, health) | ✅ Done |
| 2 | Auth and multi-tenancy | ✅ Done |
| 3 | Agents and knowledge | ✅ Done |
| 4 | Contacts, compliance, campaigns | ✅ Done (fake phone provider) |
| 5 | Telephony (Plivo) | ✅ Done: real calls verified |
| 6 | Voice engine (production) | ✅ Done: real conversation verified (latency 1.74 s vs 1.0 s target) |
| 7 | Call intelligence (AI analysis of each call) | ✅ Done: real call analysed (Sonnet 5.5) |
| 8 | Dashboard and analytics | ✅ Done: checked against real call data |
| 9 | Usage, billing, first CRM integration | ✅ Done: Google Sheets chosen; Razorpay waits for approval |
| — | Local release gate | ✅ Done, with open points (`docs/local-release-report.md`) |
| 10 | Hardening and AWS deployment (Mumbai) | 🟠 Hardening done, deployment files ready and tried locally. Nothing is on AWS yet: needs your account, domain and yes to the cost |
| 11 | Competitor benchmark + new web app (web-next, port 5174) | ✅ New web app in use. Still open: your approval of the gap table (`docs/benchmark/gap-analysis.md`), native review of Telugu/Hindi |
| 12 | Missing features from the benchmark (builder, instant leads, actions, voice library, wallet…) | ⏳ Not started |
| 13 | Call tone + agent performance scoring (backend) | ⏳ Not started (tone off by default) |
| 14 | Tone and performance screens + coaching | ⏳ Not started |
| 15 | Switch to the new web app and deploy app.vakta | 🟠 Switch done (the new app is the only website); going online waits for Phase 10 |

The prompts for Phases 11–15 are in `docs/PHASE_PROMPTS_UI_AND_PERFORMANCE.md`. Another product (Outpero) is used only as a checklist of features; Vakta never copies its look, words or names.

**Open items to remember:** Opus 5.5 is blocked by a 0 requests/min limit in your Anthropic workspace, so analysis runs on Sonnet 5.5 (`ANALYSIS_MODEL` in `.env`); latency target not met; recording not yet tried on a real call; the demo agent has no AI-identity disclosure line (decide before real customers); promotional calls blocked until a DND lookup exists; email is written to the log until you set `EMAIL_BACKEND=smtp` with your mail provider's details. Phase 9: new businesses are on the **Free** plan (10 credits, 2 calls at once, 1 agent, 3 seats); paid plans are bought in Billing & usage once the Razorpay keys are set; Google Sheets needs your Google OAuth client in `.env`.

Live status: `docs/progress.md`.
