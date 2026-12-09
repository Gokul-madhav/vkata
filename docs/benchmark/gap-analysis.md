# Gap analysis: Vakta vs the Outpero feature inventory

Phase 11, Step 1 · 2026-12-03 · Status: **waiting for your approval**

Input: [outpero-inventory.md](outpero-inventory.md) (27 rows). Each row was checked against the repo as it is today (Phases 0–9 built).

Legend: **HAVE** = equal · **HAVE-WEAKER** = exists but less than Outpero · **MISSING** = not built · **AHEAD** = Vakta already does better.

## Summary

| Mark | Rows | Count |
|---|---|---|
| AHEAD | 25, 27 | 2 |
| HAVE | 5, 15 | 2 |
| HAVE-WEAKER | 1, 3, 6, 7, 12, 14, 16, 18, 19, 20, 21, 22, 23, 24, 26 | 15 |
| MISSING | 2, 4, 8, 9, 10, 11, 13, 17 | 8 |

## Gap table

| # | Area | Mark | Evidence in Vakta | What is missing |
|---|---|---|---|---|
| 1 | Account setup | HAVE-WEAKER | `auth/router.py` `POST /auth/register`, `/verify-email`; `organizations/router.py` `POST /orgs`; `web/src/pages/auth/RegisterPage.tsx`, `OnboardingPage.tsx` | No business name / mobile field at sign-up; no mobile OTP; no "never used for marketing" note |
| 2 | First-run choice (guided vs expert) | MISSING | Onboarding is one fixed flow (`OnboardingPage.tsx`) | Choice screen + stored preference |
| 3 | Guided tour | HAVE-WEAKER | Only the "Test by phase" page (`/phases`, `app/phases.ts`) explains screens | No spotlight tours, no per-page tours, no "Take the tour" |
| 4 | Setup checklist with progress | MISSING | — | Server-side checklist state per user, progress ring, bottom bar |
| 5 | App shell (grouped sidebar, org switcher, collapse) | HAVE | `web/src/app/Layout.tsx`: grouped sidebar, org switcher, mobile menu, theme | ⌘K search, sidebar collapse on desktop, "old app" link (needed only for web-next) |
| 6 | Top bar (live meter, tour, docs, dark mode, notifications) | HAVE-WEAKER | Theme switch in `Layout.tsx`; live data only per campaign (`campaigns/live_router.py` `WS /ws/campaigns/{id}`) | Org-wide live "calls in progress · ₹/min"; notifications (none exist); help/docs link; tour button |
| 7 | Credits card | HAVE-WEAKER | `billing/router.py` `GET /billing` (plan minutes meter, `BillingPage.tsx`) | Prepaid ₹ wallet, "≈ minutes left", top-up (Razorpay waits for approval), sidebar card |
| 8 | Floating support + AI assistant | MISSING | — | Support entry point and in-app assistant |
| 9 | Home = describe-the-agent prompt box | MISSING | Home is the analytics overview (`HomePage.tsx`); agents start from a 6-step form (`AgentWizardPage.tsx`) | Prompt box, mic dictation, language + "natural/code-mixed" toggle, Templates button |
| 10 | Mode: Instant / Bulk / Inbound | MISSING | Only bulk campaigns (`campaigns/`); `calls.direction` column exists (`calls/models.py:84`) but only outbound is used | Instant-lead mode, inbound mode |
| 11 | Industry templates | MISSING | — | Seeded templates (BFSI, real estate, education, clinics, D2C, IT) with own illustrations |
| 12 | Builder wizard | HAVE-WEAKER | `AgentWizardPage.tsx`: Basics → Persona → Language & Voice → Rules → Knowledge → Review; objection list in `agents/config.py` (`objection_handling`) | Not skippable; no "next action" step; no fields-to-collect; no never-say rules; no LLM generation of the draft |
| 13 | Build progress screen | MISSING | — | Real step progress while the LLM builds the draft |
| 14 | Agent header actions | HAVE-WEAKER | `AgentPage.tsx`: name, draft/published, publish, test console link; `GET /agents/{id}` has `publish_problems` | Mode, credits used, Published toggle, Rehearse, phone test from the header, "View results" |
| 15 | Agent tabs | HAVE | `AgentPage.tsx` tabs: Overview, Persona, Voice, Rules, Knowledge, Compliance lines, Providers, Versions | Instant/trigger, Actions, Outcomes tabs (come with rows 18, 20, 21) |
| 16 | Call script editor | HAVE-WEAKER | `agents/config.py`: `greeting`, `conversation_rules`, `closing_instructions`, `end_call_conditions` (free text, length limits) | Word-for-word opening line with `{variables}`, numbered steps, strictness, character counter, language enhance, pre-call variables |
| 17 | Voice/text script assistant | MISSING | — | Change request by voice or text → LLM edit → diff → apply/undo |
| 18 | Instant tab (lead sources + calling rules) | HAVE-WEAKER | Calling rules exist for campaigns: `campaigns/schemas.py:51-57` (window, weekdays, max attempts, retry interval, retry_on, concurrency) | Lead sources (webhook, form, Meta), wait-before-calling, outside-hours behaviour, "Call a number", per-agent rules |
| 19 | Training / knowledge | HAVE-WEAKER | `knowledge/router.py`: document upload, FAQs, reprocess, search; text test console with retrieved chunks (`POST /agents/{id}/test/chat`) | Teach by photo / voice note; Facts vs Rules split; "couldn't answer" inbox from real calls. (Document upload with retrieval is already ahead) |
| 20 | Actions | HAVE-WEAKER | Voice tools `voice-engine/.../conversation/tools.py`: `send_information`, `book_slot`, `transfer_to_human`, `record_opt_out`, `end_call`; `book_slot` only creates a follow-up (`api/internal_calls.py:363`); signed webhooks + Google Sheets (`integrations/router.py`) | Real calendar booking, WhatsApp provider, custom HTTP action with saved credentials, master switch, per-action log |
| 21 | Outcomes & capture fields | HAVE-WEAKER | Fixed AI labels with confidence + evidence (`analysis/schema.py`: outcome, intent, sentiment, qualification, next action, objections, summary); outbound webhooks on `call.analyzed` | User-defined outcome labels; capture fields per agent (none today); webhook event filters |
| 22 | Voice library | HAVE-WEAKER | `agents/catalog.py`: en-IN / hi-IN / te-IN, one Bulbul voice per language, speed | Voice search/filters, samples, favourites, price tier, more languages (ta, kn, ml, mr), ambient background sound |
| 23 | Test call | HAVE-WEAKER | Phone test `POST /calls/test` + test numbers; **free browser voice test** `POST /agents/{id}/test/voice-session` (`web/src/lib/voiceCall.ts`, getUserMedia) | Pre-call acknowledgement modal; Rehearse with simulated personas. (Browser test is already ahead) |
| 24 | Leads & results (kanban) | HAVE-WEAKER | `GET /contacts` (search, tags), `GET /calls` with filters (`CallFilterBar.tsx`), follow-ups list (`FollowUpsPage.tsx`) | Leads view grouped by interest/outcome (kanban), search inside captured info, hot-lead flag, KPI tiles on that page |
| 25 | Lead drawer | AHEAD | `ContactPage.tsx` + `GET /contacts/{id}/timeline`: consents with expiry, opt-out, suppression, call history, erase | Drawer layout, notes, "Call back" from the contact (callback exists on follow-ups: `POST /followups/{id}/callback`) |
| 26 | Instant leads page | HAVE-WEAKER | Calls list (`CallsPage.tsx`) has filters, sort, pages; analytics summary | Activity/Analytics/Queue/Sources tabs, column chooser, export CSV, "Send a test lead" |
| 27 | Call drawer | AHEAD | `CallPage.tsx`: recording player, **transcript synced to audio** (click to seek), status history, latency per turn, cost; AI analysis with **evidence quotes + confidence + human corrections** (`analysis/router.py`) | Drawer form, share summary, add note, edit outcome from a dropdown, talk ratio (by time: Phase 13) |

## Where Vakta is already ahead (section B of the inventory)

| B target | State today |
|---|---|
| 1 Trust & compliance | **Ahead**: consent with expiry, DND fail-closed, opt-out, number series, calling window, campaign preflight with reasons (`compliance/gate.py`, `campaigns/checks.py`, `GET /campaigns/{id}/preflight`) |
| 2 Better call review | **Mostly ahead**: synced transcript, evidence + confidence, corrections. Missing: tone timeline (Phase 13), audit of who listened |
| 3 Performance + tone | Missing (Phases 13–14) |
| 4 Versioning | **Partly ahead**: version history + restore (`/agents/{id}/versions`, `/restore`). Missing: diff, "which version handled this call" in the UI |
| 5 Real knowledge base | **Partly ahead**: document upload + retrieval. Missing: citations shown in calls, couldn't-answer inbox |
| 6 Free browser test | **Ahead** (row 23). Missing: personas |
| 7 Typed capture fields | Missing |
| 8 Code-mixed language | Partly: Telugu–English prompts tested in Phase 6; no UI i18n |
| 9 Script editor with diff | Missing |
| 10 Transparent cost | Partly: telephony cost per call; other metrics not priced (Phase 9 note) |
| 11 Live operations | Partly: per-campaign live WebSocket, pause/resume/stop |
| 12 Keyboard + accessible | Partly: Radix-style focus rules in the kit; no ⌘K, no axe gate yet |

## Backend work needed for each MISSING / HAVE-WEAKER row (feeds Phase 12)

| Row | Backend work |
|---|---|
| 1 | `users.mobile`, `orgs.business_name`; OTP send/verify endpoints (SMS vendor = paid → ask first; console stub locally) |
| 2, 3, 4 | `user_onboarding` table (choice, tours seen, checklist steps); `GET/PATCH /me/onboarding`; checklist steps derived from real data (agent exists, test call done, version published, number active, contacts, first live call) |
| 6, 14 | Org-wide live channel: `WS /ws/org/live` (calls in progress + ₹/min from `calls` + cost); `notifications` table + `GET /notifications`, mark-read |
| 7 | Wallet: `wallet_ledger` (top-up, call debit), balance, avg cost/min → "≈ minutes left"; dispatcher blocks at zero; payment provider after approval |
| 8 | Support link (config); AI assistant = later, needs a scope decision |
| 9, 11, 12, 13 | `agent_templates` seed table; `POST /agents/generate` (brief + language + mode + wizard answers → LLM structured output → **new draft version**, schema-validated); generation job with step status for the progress screen; STT for dictation (existing Sarvam) |
| 10, 18, 26 | Instant leads: `lead_sources` (signed webhook, form snippet, CSV), `leads` with consent text, `instant_rules` per agent (wait, window, days, outside-hours, retries) → existing gate + dispatcher; inbound: Plivo inbound number → answer URL → voice pipeline (verify Plivo docs first); lead activity/queue endpoints; CSV export |
| 15, 16 | Script model in `AgentConfig`: `opening_line` with `{variables}`, `steps[]`, `strictness`, `pre_call_variables`; prompt builder update + prompt template version bump |
| 17 | `POST /agents/{id}/script/suggest` (text or audio) → proposed config + JSON diff; apply = normal draft PATCH with `expected_revision` |
| 19 | Knowledge `kind` = fact/rule/doc; teach by image (vision/OCR) and voice note (STT); `unanswered_questions` captured by analysis → `POST …/teach` |
| 20 | `actions` table (type, config, encrypted credentials, enabled), `action_runs` log; Google Calendar free/busy + insert; WhatsApp provider interface (one vendor after approval); custom HTTP action reusing the SSRF guard |
| 21 | `outcome_definitions` and typed `capture_fields` per agent version; analysis extracts captured values with validation per type; `call_captured_values` table; webhook event filters |
| 22 | Voice catalog from TTS vendor APIs (verify Sarvam voice list), samples cached in MinIO, `voice_favourites`, price tier; more languages after testing; ambient sound mixing in voice-engine |
| 23 | Rehearse: `test_runs` table, LLM customer persona vs agent (text first) |
| 24, 25 | Leads view = contacts + latest analysis + captured values: `GET /leads` with group-by, captured-info search; contact notes; call back from contact through the dispatcher |
| 27 | `call_notes`; share summary (copy text; WhatsApp/email later); recording-access audit entries |

## Notes and open points

- The 27 screenshots are **not in the repo** (`docs/benchmark/screens/` is empty). The table is built from the written inventory. Drop them in if you want me to re-check any row.
- Phase 10 (AWS) and the local release gate are still not started. Phases 11–14 are local and do not need them; Phase 15 (deploy) does.
- Paid vendors that Phase 12 will need your approval for: SMS OTP, WhatsApp provider, payment provider (Razorpay already waiting), Meta Lead Ads app review.
