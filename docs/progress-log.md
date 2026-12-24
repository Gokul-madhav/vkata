# Progress log (history)

Detailed per-phase logs, newest first. The current status table is in [progress.md](progress.md). Read only when you need the history of one phase.

## Final version loaded locally (2026-12-24)

Fix lists 1 to 4 and the last small edits are in. Migrations 0024 to 0026 applied to the owner's local database with the same row counts before and after. Results and the open Hindi "800" fault: section 0 of [local-release-report.md](local-release-report.md). Nothing is committed yet; nothing is on AWS.

## Release gate + Phase 10 preparation (2026-12-23)

The owner gave full authority for both. Results and open points: [local-release-report.md](local-release-report.md).
- **Decisions:** one-server AWS pilot (ADR 0003, option A) instead of Fargate; no paid AWS resource is created without the owner; the new web app is the only website, the old app stays in the repo behind the compose profile `legacy` (folder not renamed).
- **Voice engine:** early reply during the end-of-turn wait (Pipecat speculation gate), fixed opt-out check in 6 languages, facts are looked up in every language before saying "I'll check".
- **Backend:** see section 3 of the report. New tests: `test_hardening.py`, `test_hardening_calls.py`. No migration (head 0023).
- **Analysis prompt** `call-analysis/v2`: "interested" is defined.
- **Deployment:** `infra/prod`, `infra/terraform`, `scripts/prod`, `deploy.yml`, seven runbooks; rehearsed locally with fake outside services.
- **Not done:** `terraform apply`, real Let's Encrypt certificates, a real phone call with this version, load test.

## Phase 11 log (2026-12-03 → 2026-12-08)

**Pulled forward from Phase 12 at the owner's request (2026-12-08): agent builder + "Edit with AI".** Gap rows 9 (describe-the-agent home), 13 (build progress), 17 (script assistant) and part of 11 (templates: text cards, no photos) are built. Agent config gains `call_flow` and `capture_fields`; prompt template v3. Captured values are asked for on the call but **not yet extracted into a field per call** by the analysis (next step). Instant and inbound modes are shown as "coming later". Checks: 602 api tests, 14 web-next tests, typecheck/lint/build clean. Not yet tried against the real model.


**Step 4 done (2026-12-08): every screen moved into web-next.** Same API, no backend change.
- Screens: Calls (URL filters, saved views, DataTable with sort/columns/CSV, drawer + full page: recording with waveform/speed/download, synced transcript, analysis + corrections, cost, latency, history, webhooks), Agents (4-step wizard, tabbed editor with sticky save bar, publish dialog, versions + copy into draft, text + voice test console), Knowledge, Contacts (list, contact page with consent/opt-out/erase/timeline, 4-step CSV/Excel import), Campaigns (4-step wizard, readiness, launch/schedule, pause/resume/stop/duplicate, live panel), Follow-ups (list with chips + Kanban board), Analytics (KPI row, trend chart with table view, bar lists, by campaign/agent), Integrations, Billing & usage, Team, Organization, Compliance, sign-up, forgot/reset password, verify email, accept invite, onboarding, System status, Test by phase.
- New kit parts: Notice, DataTable (virtualised above 200 rows), FilterBar/FilterSelect/DateRangePicker/SearchBox, SavedViews, DropdownMenu, AudioPlayer, TranscriptView, ChartCard/BarList/TrendChart, Timeline, Stepper, ChipInput, Combobox, Kanban.
- Every screen is a lazy chunk; the "still in the old app" page is gone. The old app stays on :5173 until Phase 15.
- Checks: typecheck clean, lint 0 errors (9 fast-refresh warnings), 12 tests pass (incl. a test that every text key has English), production build OK.

**Deviations from the Phase 11 prompt:** no Storybook (the `/kit` page stands in); charts are hand-built SVG, not Recharts; no VoiceCard (no voice-sample endpoint); no org-wide "live calls · ₹/min" in the top bar and no notifications (both need new backend endpoints); saved views live in the browser only; the Kanban moves cards with buttons, not drag; the "Test by phase" checklist stays in English; Telugu/Hindi cover menus, common words, statuses and page titles only — the longer help text on new screens falls back to English.

**Not done (quality gates):** axe accessibility run, Playwright visual snapshots, Lighthouse, before/after screenshots in `docs/ui/after/`; not yet checked by eye in a browser. Main bundle is 553 kB (175 kB gzip) because all three language files load up front.


Phase 10 is set aside for now at the owner's request: Phase 11 runs only locally. Phase 15 still needs Phase 10.

**Step 3 (foundation) built:** `apps/web-next` on http://localhost:5174 (React + Vite + TS + Tailwind, same API).
- Brand A tokens (CSS variables + Tailwind theme, light/dark, fixed status tones ok/warn/bad/neutral/hot, every status = icon + word + colour); fonts bundled.
- i18n (react-i18next) with English, Telugu, Hindi; every string goes through it. Telugu/Hindi need a native review.
- Kit: Button, IconButton, Input, Textarea, Select, Checkbox, Switch, SegmentedControl, Badge, StatusPill, Card, StatTile, Tabs, Dialog, ConfirmDialog, Drawer, Toast, Tooltip, Skeleton/Loading, EmptyState, ErrorState, PageHeader, CommandPalette, Wordmark. Gallery page `/kit` instead of Storybook for now.
- Shell: sidebar Agents / Results / Calling / Workspace, org switcher, collapse, mobile menu, Ctrl/⌘K palette (pages + actions), language + theme switch, help, "Use old app", minutes-used card from `GET /billing`.
- Pages: sign-in, Overview (real `GET /analytics/summary`), and every other screen says "still in the old app" with a link to the same page on :5173.
- Docker service `web-next`, `make web-next-build` / `web-next-dev` (hot reload on :5175), lint/typecheck/test wired into `make check`; API CORS default now allows :5174.
- Checks: typecheck clean, lint clean (1 warning), 6 web-next tests pass.

**Not yet in Step 3:** Storybook; Combobox, ChipInput, DropdownMenu, DataTable, FilterBar, DateRangePicker, Kanban, Stepper, AudioPlayer, TranscriptView, Timeline, ChartCard, VoiceCard, Spotlight tour, Checklist; org-wide live "on calls · ₹/min" in the top bar (needs a new backend endpoint; only per-campaign live exists); notifications (none exist). Not checked by eye in a browser yet.

**Known risk:** both apps share one refresh cookie on localhost:8000. Two tabs (5173 + 5174) refreshing at the same moment could look like token reuse and sign you out of both; sign in again if it happens.

**Step 2 done, A chosen:** two brand directions in `docs/ui/brand.md`: **A "Ink & Peacock"** (warm, calm, serif, peacock teal) and **B "Control Room"** (graphite, dense, mono numbers, rani pink). You chose **A** the same day; the preview page was removed.

**Step 1 done (waiting for approval):** phases 11–15 added to the plan (`PHASE_PROMPTS.md`, `docs/PHASE_PROMPTS_UI_AND_PERFORMANCE.md`, the app's "Test by phase" page). Inventory copied to `docs/benchmark/outpero-inventory.md`. Gap table in `docs/benchmark/gap-analysis.md`: 2 AHEAD, 2 HAVE, 15 HAVE-WEAKER, 8 MISSING, with backend work per row for Phase 12.

**Open:** benchmark screenshots are not in the repo (`docs/benchmark/screens/` is empty). Next: Step 2, two brand directions.

## Phase 9 log (2026-12-02)

**Decided with the owner:** the first integration is **Google Sheets**; billing is the **interface only** (a "manual" provider), Razorpay is built later once test keys and approval are given.

**Built**
- Migration 0010: `plans` (Trial ₹0: 100 min, 2 concurrent, 2 agents, 3 seats; Starter ₹4,999: 1,000/5/5/5; Growth ₹19,999: 5,000/20/20/20; prices are placeholders to change), `subscriptions` (every org, new and existing, starts on Trial; the period rolls monthly), `usage_daily`, `webhook_endpoints`, `integrations`, `outbound_deliveries`, `delivery_queue`.
- Usage only from persisted events: call minutes = provider-billed seconds (talk time when none) and telephony cost from `calls`; STT seconds, LLM and analysis tokens, TTS characters from `usage_records`. `usage.aggregate` (every 10 min) rebuilds yesterday and today; `scripts/rebuild_usage.py` rebuilds any range; "Refresh usage now" on the page.
- Limits: minutes per period (live from `calls`) and a cancelled subscription stop the dispatcher (calls wait, not fail) and refuse test calls (402); concurrency = min(plan, `ORG_DEFAULT_MAX_CONCURRENT` / org override); agents and seats (members + pending invites) refused at create/invite (402).
- `GET /billing`, `/billing/plans`, `POST /billing/plan` (owner, self-serve manual provider), `/billing/usage/refresh`, `/billing/invoices` (empty for manual).
- Outbound events via an outbox in the same transaction: `call.completed`, `call.analyzed`, `followup.created` (+ `webhook.test`). HMAC-SHA256 signatures (`t.body`), retries 1 m/5 m/30 m/2 h/6 h, delivery log, replay with the same event id, SSRF guard (public https only, re-checked after DNS, no redirects). Secrets encrypted with Fernet (`ENCRYPTION_KEYS`), shown once.
- Google Sheets: OAuth code flow with PKCE + single-use state, `drive.file` scope, creates "vkata calls" with a header, appends one RAW row per event (phone masked unless enabled), refreshes tokens, revoke on disconnect. Tokens encrypted, never returned.
- Web: Billing & usage page (meters, paused notice, usage table, minutes per day, plans), Integrations page (Sheets card, endpoints, delivery log with replay). No placeholder screens remain.

**Verified on your data:** migration applied; 18 orgs on Trial; your org: 10.0 of 100 minutes, 1 of 2 agents, not blocked; usage rebuilt from Nov 1 (call minutes 10.0, telephony cost 0.048, STT 403 s, TTS 4,309 chars, analysis 14,536 + 2,630 tokens). Delivery sweep running every 5 s.

**Checks:** `make check` green: Python 532 tests (10 new: usage reconciles exactly with call records and is idempotent, billing page/plan change permissions, minutes limit holds a campaign then a bigger plan releases it, concurrency/agents/seats limits, secret shown once and encrypted at rest, URL rules, signed + retried + failed + replayed delivery, tenancy of endpoints/deliveries, unsubscribed/inactive endpoints get nothing, private address after DNS fails without retry, full Google Sheets flow with no token in any response); web 65 tests.

**Not done / open**
- Razorpay (subscriptions, signed webhooks, invoices): interface ready (`billing/provider.py`), waiting for approval and test keys.
- Google Sheets not tried against real Google (needs your OAuth client in `.env`); tested with a fake Google.
- No real webhook sent from the running stack (would send data to an outside service); covered by tests. Try it with webhook.site from the Integrations page.
- Plan prices/limits are placeholders. Trial = 2 agents: delete one or switch plan if you need more.
- Cost per metric other than telephony is not priced (no vendor price table yet).

## Phase 8 log (2026-12-02)

**Built**
- `GET /calls` is now a page (`items, total, page, page_size`) with server-side filters (date range in the org's time zone, campaign, agent, status, AI outcome, intent, sentiment), search (contact name or last digits) and sort. Call detail adds contact, campaign and agent version.
- `GET /analytics/summary`: every master-prompt 5I metric (totals, answer rate, avg talk time, minutes, outcome/intent/sentiment/satisfaction distributions, campaign and agent performance, follow-ups due, day/week/month trend, latency p50/p95, cost per call), same filters. Plain aggregate SQL, no materialised views yet.
- Follow-ups: migration 0009 (assignee, due date, priority, notes, callback time + call); `GET /followups`, `PATCH /followups/{id}` (agent+), `POST /followups/{id}/callback` (manager+, through the campaign dispatcher so the gate and calling window apply), all audited; erasure blanks notes.
- Live campaign view: state machine marks the campaign; an `after_commit` hook publishes to Redis; `POST /campaigns/{id}/live-ticket` + `WS /api/v1/ws/campaigns/{id}` (single-use ticket, origin check, 4401/4403 close codes, snapshot on every change and every 10 s).
- Web: Overview dashboard on Home (last 30 days), Analytics page (filters in the URL, KPI tiles, trend line with hover and table view, bar lists, campaign/agent tables), Calls history (search, filters, sort, pages), call page (contact/campaign/agent links, transcript highlighted while the recording plays, click a time to jump), Follow-ups page, Live calls card on running campaigns. Charts are plain SVG with the dataviz reference palette (validated light and dark).

**Verified:** analytics on your real data: 4 answered calls, latency p50 1.74 s / p95 2.08 s (same as the Phase 6 measurement), meeting_scheduled + high intent from the analysed call, 2 open follow-ups.

**Checks:** `make check` green: Python 522 tests (6 new: exact analytics numbers, filters/paging, follow-up permissions, callback through the dispatcher, publish only after commit, WebSocket rejects reused/unknown tickets, other orgs and foreign origins); web 61 tests (4 new). One older web test (`auth.test.tsx` sign-in) failed once and passed on two re-runs: flaky, not related.

**Not done / open**
- Recording playback sync not tried on a real recording (none exists yet: Kavya v2 has no recording disclosure). Transcript times are from the stream start; the recording starts at answer, so they can be off by about a second.
- No materialised views: fine at pilot volume; revisit if analytics gets slow (Phase 10).
- Plivo sends no currency, so cost per call shows a number with no currency.
- No reminders/notifications for due follow-ups yet (architecture only, per spec 5K).

## Phase 7 log (2026-12-02)

**Built**
- Migration 0008: `call_analytics` (one per call: AI result jsonb kept untouched + displayed columns), `call_analytics_corrections` (append-only; only free text can be blanked on erasure), `analysis_queue` (global, ids only), follow-up kind `callback`, column-level `UPDATE (quantity)` on `usage_records` for re-runs.
- `app/modules/analysis/`: Pydantic schema + hand-written JSON schema for Claude structured outputs (`output_config.format`), versioned prompt `call-analysis/v1`, analyzer (server-side refusal fallbacks beta on Opus/Sonnet), service (telephony facts and no-speech rule need no model; one schema retry; evidence quotes checked against the transcript; usage; follow-up rules R1–R4), router (GET analysis, POST corrections agent+, POST rerun manager+, GET dataset manager+, all audited).
- The state machine queues every call that reaches a final status in the same transaction; `analysis.sweep` (beat 10 s) leases due calls (5 min lease, `SKIP LOCKED`) and enqueues `analysis.analyse_call`; retryable errors back off (60 s, 120 s…), max 3 attempts.
- DPDP erasure blanks the AI result, summary and correction notes; labels stay for analytics.
- Web: Call analysis card on the call page (AI estimate label, confidence, quotes that jump to the transcript line, Correct per field showing the AI value beside the correction, history, Analyse again).
- `scripts/eval_analysis.py`: per-field accuracy and confusion from the dataset export to `docs/evals/`.

**Verified on the real call** `7fde0275…` (Kavya, Telugu, 167 s): Sonnet 5.5 returned meeting_scheduled / high intent / positive / satisfaction 80 / qualified / transfer_to_human; 15 evidence quotes all verified (0 dropped); 5,239 input + 1,123 output tokens recorded; rule R4 added a `human_callback` beside the agent's own `book_slot`.

**Checks:** `make check` green: Python 516 tests (13 new), ruff, mypy strict; web 57 tests (2 new + 1 updated), lint, typecheck.

**Not done / open**
- Opus 5.5 (the default) can't run on this Anthropic workspace (0 requests/min limit): `ANALYSIS_MODEL=claude-sonnet-5-5` in `.env`. Raise the limit or keep Sonnet.
- `next_action` = transfer_to_human on a call that already booked a visit is arguable: correct it in the UI if you disagree; corrections build the eval dataset.
- No evaluation run yet (needs corrected calls). Calls before today are not analysed automatically (only the one above was queued by hand).
- No per-org model picker in Settings yet (organization setting `analysis_model` via the database only).

## Phase 5/6 completion (2026-12-02, evening)

**Real conversation verified:** a test call from the app to the developer's phone, Kavya (Greenleaf demo) v2, 167 s in Telugu: 19 transcript segments, 8 latency rows, `book_slot` follow-up ("1 BHK site visit in Gachibowli or Kokapet, budget 70–80 lakh… tomorrow 10 am"), end reason `callback_requested`, usage stored (166 s call, 156 s STT audio, 1,101 LLM output tokens + 27,134 cache-read, 1,296 TTS characters), billed 180 s.

**Bug found by the real call and fixed:** Plivo sends the stream's extra headers as `{X-PH-t=TOKEN}`; the voice-engine didn't recognise it and hung up 1 s after answer. Fixed in `plivo_stream.py` with tests for every form (voice-engine tests 45 passed).

**Results:** latency p50 1.74 s / max 2.21 s over 7 turns (LLM first token 0.70 s is the largest part); see ADR 0001. Hangup fields and 30-second billing pulses confirmed, no currency field (ADR 0002 P1 closed).

**Not verified / remaining**
- Recording on a real call: Kavya v2 has no recording-disclosure line, so calls aren't recorded (your 2026-12-01 decision). To check it, add the line, publish, call once.
- No AI-identity line on Kavya v2 either: the call opened straight with the greeting. Compliance item H1 (`compliance.md`) expects the AI disclosure; decide before real customers.
- Latency target not met; one call is a small sample (20+ at the local release gate). Mouth-to-ear delay not measured.
- Transfer to a human not tried on a real call (handoff off for Kavya).
- Cost currency unknown from the API: check the Plivo invoice.

## Phase 5/6 log (2026-12-02)

**Real PSTN path verified (first real call):** test call to the developer's phone from `+918031990069` (Plivo landline). Plivo dialled; `ring` and `hangup` callbacks arrived through the ngrok tunnel with **valid V3 signatures**; history `queued → validating → initiating → ringing → no_answer` (hangup cause `Ring Timeout Reached`, source Plivo, billed 0 s, cost 0.00000 with an empty currency). Nobody answered, so answer → stream → conversation → recording → billing is **still unverified on a real call**.

**Built today**
- **Web:** `/calls` (test call form, history with status filter, live refresh) and `/calls/:id` (details, status history, transcript, per-turn latency, follow-ups, recordings with a Listen button, webhooks with signature status); `/phases` (Test by phase); sidebar shows every planned screen with a phase tag; placeholder pages for Follow-ups, Analytics (Phase 8), Integrations, Billing (Phase 9).
- **Test numbers (migration 0007):** a manager adds any phone under *Calls → Test numbers* after ticking that the person agreed to receive test calls from an AI agent (audited, masked). Test calls go to these numbers or `DIAL_ALLOWLIST`; the local dial guard lets a test call to an approved number through (`DialRequest.approved_test_number`); the org's do-not-call list always wins (`number_suppressed`). Campaigns never use this list. RLS forced.

**Verified on this machine:** ruff, mypy strict (161 files), **pytest 494 passed** (new: test numbers end to end incl. consent, roles, cross-org, suppression, removal; guard unit test), **vitest 55 passed**.

**To finish Phase 5 and 6 (needs you):**
1. Sign in as your own account → *Settings → Compliance*: KYC, A2P declaration, add `+918031990069` as a calling number (I can't attest these for you).
2. *Calls → Test numbers*: add your phone, tick the consent box.
3. *Calls → Place a test call* with Kavya, **answer**, talk for a minute (English/Hindi/Telugu), hang up. Repeat 3–5 times for a latency p50/p95.
4. Then: call page shows transcript, latency per turn, recording, billing and cost currency → ADR 0002 P1 closed; latency vs the 1.0 s target goes into ADR 0001.

## Phase 5 log (2026-11-30)

**Built**
- **Plivo facts verified** from the official docs and SDK source (ADR 0002): Make Call, callbacks, hangup causes, signature V3, `<Stream>` and its protocol, `<Speak>`, Record API, limits. Gaps recorded (hangup payload fields, cost currency, 404 behaviour).
- **Database (migration 0005):** `call_webhook_events` (raw callbacks, dedupe, signature flag), `recordings`; billing/hangup/stream fields on `calls`; RLS forced on both new tables.
- **api, telephony:** `PlivoProvider` (httpx: dial with signed callback URLs, hang up, live/CDR lookup, record); V3 signature check; callback parser and hangup mapping; Answer URL (`<Speak>` disclosures + `<Stream>` with a per-call token, or `<Hangup/>`); webhook endpoints (store → dedupe → enqueue → 200); processing through the state machine; reconciliation; recording start/copy to S3/purge; `DIAL_ALLOWLIST`; provider factory.
- **api, calls:** list, detail (history, webhooks, recordings, billing), recording link (audited), `POST /calls/test` (allow-listed number, same gate/limits/state machine); `POST /internal/v1/voice-sessions`. Erasure now covers recordings and callback payloads.
- **dispatcher:** dial after commit with time limit and ring timeout; an ambiguous dial (timeout after sending, 5xx) stays `initiating` and is never re-dialled; `no_retry` for lost calls; transitions use the dispatcher clock.
- **worker:** `telephony.process_webhook`, `start_recording`, `fetch_recording` (backoff), `purge_recordings`, `reconcile` (beat, 60 s).
- **voice-engine:** `/ws/plivo` reads the start event, opens the voice session with the token, plays a chime, closes.

**Verified on this machine**
- `make check`: ruff clean, mypy strict (143 files), **pytest 458 passed** (60 new: signatures, mapping, tokens, XML, Plivo client, webhooks incl. bad signature / duplicates / out of order, reconciliation, recordings, erasure, **worker crash mid-dial never dials twice**, test call), vitest 45 passed, web build OK.
- Our V3 signature code gives the same result as the official Plivo SDK on 5 cases.
- Live run on the local stack (real worker, beat, voice-engine, MinIO; Plivo replaced by signed requests): allow-list and calling-window refusals; ring → worker; forged signature 403; Answer XML; voice-engine validated the token, played the chime, closed; hangup twice → one row, `completed`, billed 60 s, cost; recording started on answer, callback → pending, copied to MinIO; history `validating → initiating → ringing → answered → in_progress → completed`.
- **Bug found by the live run and fixed:** the recording row took the worker's provider name instead of the call's.

**Not verified / remaining**
- **No real PSTN call yet**: needs your rotated Plivo credentials, `PLIVO_FROM_NUMBER` added as a calling number, a tunnel and your phone in `DIAL_ALLOWLIST` (`docs/runbooks/plivo-test-call.md`). Then confirm ADR 0002 P1 (hangup fields, currency).
- Interim disclosures use Plivo's en-US voice (no en-IN/hi-IN in `<Speak>`); the conversation is Phase 6.
- No web pages for calls/recordings yet (Phase 7). Prettier `--check` unchanged (older files).
- One Plivo account for all orgs (R3).

**Verify**
```
make up
make check
# Real call: docs/runbooks/plivo-test-call.md
```

## Phase 4 log (2026-11-29 → 2026-11-30)

**Built**
- **Regulation read first (R4):** TRAI TCCCPR 3rd Amendment 2026 gazette text; facts with clause numbers in `compliance.md` and ADR 0007.
- **Database (migration 0004):** compliance profile, calling numbers, contacts (+ tags, consent records, imports), suppression list, campaigns, campaign jobs, calls, call events, idempotency keys; global `dispatch_registry` and `call_slots`. RLS forced on all 12 tenant tables; consent rows and call events are append-only for the app role.
- **api, compliance:** the pure gate `is_callable` (every reason returned; series/BFSI/DLT/A2P/KYC/suppression/DND fail-closed/consent/window), profile, calling numbers (mobiles refused), reference data.
- **api, contacts:** CRUD with Indian E.164 normalisation, tags, custom fields, consent add/revoke, opt-out (suppress + revoke + cancel queued calls in one transaction), DPDP erasure, timeline, suppression list.
- **api, imports:** CSV/XLSX upload → suggested mapping → preview of every row → confirm (Celery `contacts.import_file`) → counts + error-report CSV.
- **api, campaigns:** create/edit (draft), preflight, start/schedule with Idempotency-Key, pause/resume/stop/duplicate/delete; jobs created under the campaign lock.
- **worker:** `campaigns.dispatch` every 2 s (SKIP LOCKED claims, re-gate per dial, Redis CPS token, slot leases under an advisory lock, provider/org/campaign limits, retries, stale-claim recovery) and `telephony.fake_event` driving FakeProvider.
- **web:** Contacts (search, tag/consent/status filters, add), contact page (details, edit, consent records, opt-out/delete/erase with confirmation, timeline), import wizard, Campaigns list with progress, campaign form, campaign page (readiness, launch now or schedule, controls, progress), Compliance settings (profile, numbers, do-not-call list). Nav entries added. Viewer/manager/admin rights mirrored from the API.

**Verified on this machine**
- `make check`: ruff clean, mypy strict (125 files), **pytest 398 passed** (65-case gate matrix; duplicate start; concurrency and CPS limits under parallel workers, mutation-checked by removing the advisory lock; paused/stopped campaigns dispatch nothing; imports; consent; erasure; RLS), **vitest 45 passed** (15 new), web tsc/eslint clean, `vite build` OK.
- Live run against the stack with the real worker and beat: start refused listing KYC/A2P/DLT entity/DLT header → mobile refused as calling number → preflight 4/4 → start 202, replay same 4 jobs, new key 409 → never more than 2 calls in flight → completed 2, no answer 1, busy 1 with retry queued → stop cancelled the retry → opted-out contact never dialled.
- **Bug found by the live run and fixed:** the dev database still had the first version of migration 0004 (campaign status without `stopping`), so *Stop* returned 500 in dev only; tests passed because the test database had the new version. Re-ran 0004 on the dev database (it held only live-run data).

**Not verified / remaining**
- No real dialling (Phase 5). Promotional campaigns cannot dial at all: no DND/preference lookup exists (R5, ADR 0007 L4).
- Legal questions L1–L6 in ADR 0007 (landlines for non-1601 sectors, inferred consent, DLT consent registration, self-attested KYC/A2P).
- Web screens covered by component tests, not clicked through by me in a browser. Onboarding compliance steps and a live call list are not built.
- Prettier `--check` reports 47 files (mostly Phase 1–3 files never formatted); left as is.
- Test accounts from the live runs exist locally (`p4.*@example.com`).

**Verify**
```
make up
make check
# Browser: Settings → Compliance: fill KYC/A2P/DLT, add a 1601 number and set its header to Approved
# Contacts → Import CSV / Excel (or Add contact) → record Service consent
# Campaigns → New campaign → Save as draft → Start now; watch progress
# (FakeProvider: numbers ending 0–5 complete, 6 no answer, 7 busy, 8 failed, 9 rejected)
```

## Phase 3 log (2026-11-29)

**Built**
- **Database (migration 0003):** `agents` (draft JSONB + revision), `agent_versions` (immutable snapshot + rendered prompt + typed provider columns; app has SELECT/INSERT only and a BEFORE UPDATE trigger raises), `knowledge_documents`, `knowledge_chunks` (`vector(1536)`, HNSW cosine index). RLS forced on all four.
- **api, agents:** create, list, get, edit draft (optimistic `expected_revision`), soft delete (admin), publish (completeness checks, `no_changes`), versions list/view, restore a version into the draft, rendered prompt preview, model catalog. Deterministic prompt template `agent-prompt/v1` with snapshot tests.
- **api, knowledge:** upload PDF/DOCX/TXT/MD to MinIO (10 MB, magic-byte sniffing, DOCX zip-bomb limits, dedupe), FAQs, reprocess, delete, search. Celery task extracts → chunks → embeds (OpenAI `text-embedding-3-small`) → stores; status uploaded/processing/ready/failed with readable errors. `retrieve()` is tenant + agent filtered.
- **api, test console:** `POST /agents/{id}/test/chat` with Claude Haiku 5.5 (or the version's model), knowledge in the user turn, retrieved chunks with scores returned, per-user rate limit.
- **api, internal:** `/internal/v1/agent-versions/{id}/config` (Redis-cached) and `/retrieve`, service JWT with an org claim; voice-engine `InternalApiClient`.
- **web:** AI agents list, 6-step creation wizard, agent page with tabs (Overview with prompt preview, Persona, Language & voice, Rules, Disclosures, Providers, Knowledge, Versions), save/publish/restore, test console with the retrieved-knowledge panel, Knowledge base page (upload by drag-drop, FAQs, status polling, retry, delete, search). Read-only below manager.

**Verified on this machine**
- `make check` exits 0: ruff clean, mypy strict 90 files, **pytest 149 passed** (immutability via grants and trigger, prompt snapshots, upload validation, cross-org retrieval returns nothing, RLS, Celery success/failure/idempotency, internal auth, rate limits), **vitest 28 passed** (10 new: list by role, wizard create, save with revision + publish, conflict, publish blockers, viewer read-only, test console chunks, upload + FAQ, oversize rejection).
- `make up`: all services healthy; `migrate` applied 0003; worker registers `knowledge.process_document`.
- Live run against the stack: register → create agent → FAQ + TXT upload (201) → duplicate 409 → spoofed PDF 415 → worker marks both *failed* "OPENAI_API_KEY is not set…" → test chat with the real Claude key (200, ~3.5 s round trip, sensible reply, says it will check the price instead of inventing it) → publish v1 → publish again 409 `no_changes` → internal config with a voice-engine-minted token 200, bad token 401 → internal routes absent from OpenAPI.
- **Bug found by the live run and fixed:** the worker process didn't import the full model registry, so every task crashed with `NoReferencedTableError` and documents stayed *Queued*. Fixed, with a fresh-process regression test.

**Not verified / remaining**
- **Embeddings verified live (later the same day):** OpenAI key added; search from India takes ~260–390 ms per query. First check: native-script Hindi/Telugu queries scored 0.07–0.15, below `KNOWLEDGE_MIN_SCORE` 0.2, so they got no knowledge. **Two fixes applied:** (1) chunks 1200/200 → 600/100 chars, so a detail (the pool) isn't diluted by a whole document; (2) the demo agent's FAQs now exist in English, Hindi and Telugu script (18 FAQs + project sheet; `scripts/seed_demo_agent.py`). On a fixed 10-question set (en, Hinglish, Tenglish, Hindi, Telugu; 5 worded unlike any FAQ), the right knowledge reaches the agent for **3/10 before → 5/10 after chunking → 9/10 after both**. Remaining miss: "क्या वहाँ जिम और क्लबहाउस है?" (0.09). Lesson for customers: write FAQs in each calling language.
- Web screens are covered by component tests, not clicked through by me in a browser.
- The test console replied in Hinglish to a Hinglish message although the agent is English-only; the prompt tells it to mirror code-mixing. Tune in Phase 6 if you want stricter language holding.
- ADR 0006 risks: no OCR, no virus scan (hook only), estimated token counts, re-embed needed if the embedding model changes.
- Test accounts from the live runs exist locally (`p3.*@example.com`).
- My one-off `prettier --write` on `apps/web/src` was reverted for 35 of 45 files; 10 Phase 1–2 files (`api/orgs.ts`, `app/Layout.tsx`, `app/router.tsx`, `auth/auth.test.tsx`, `auth/guards.tsx`, `components/ui/Button.tsx`, `pages/StatusPage.tsx`, `pages/auth/AcceptInvitePage.tsx`, `pages/settings/TeamPage.tsx`, `styles/index.css`) keep prettier's line wrapping; content is unchanged.

**Verify**
```
make up
make check
# Browser: http://localhost:5173 → AI agents → New agent → finish the wizard
# → Knowledge tab: add an FAQ (needs OPENAI_API_KEY to become Ready)
# → Test console: chat; the right panel shows which knowledge was used → Publish
```

## Phase 2 log (2026-11-29)

**Built**
- **Database (migration 0002):**
  - Tables: `users`, `organizations`, `organization_members`, `invitations`, `refresh_tokens` and `audit_logs`, plus the `citext` extension.
  - The `app_user` role: no superuser, no BYPASSRLS, and not the table owner.
  - RLS enabled and forced on members, invitations and audit logs, with a policy per access path. `audit_logs` is append-only for the app (no UPDATE/DELETE grant).
  - A one-shot `migrate` compose service, so `make up` always reaches the latest migration before the api starts.
- **api, tenancy core:**
  - `TenantSession` re-applies `app.current_org_id`, `current_user_id` and `invite_token_hash` at the start of every transaction.
  - `TenantRepository` always filters and stamps `organization_id`.
  - Dependencies: `current_user`, `org_context` (resolves `X-Org-Id` against membership; 404 for non-members) and `require_role(...)`.
- **api, auth:**
  - Register (creates an org with you as owner), login, refresh (rotation and reuse detection), logout (revokes the family), verify email, resend, forgot and reset password (signs out every device), and `/auth/me`.
  - Argon2id with rehash-on-login, and a password policy.
  - Signed single-use email links whose token is in the URL fragment.
  - A console email sender (dev).
  - Redis rate limits on login, signup, reset and resend.
- **api, organisations, members, invitations and audit:**
  - Create, read and update the org.
  - Members: list, change role and remove, with owner and last-owner rules.
  - Invitations: create (re-invite replaces the old link), list, revoke, preview and accept (email must match; accepting verifies the email).
  - `GET /audit-logs`, keyset-paginated.
  - The audit service masks emails and drops secret-like fields.
- **web:**
  - Sign in, create account, forgot and reset password, verify email, accept invitation (works signed in or out), and onboarding (create an organization).
  - Home, Team (invite, change role, remove or leave, pending invitations with revoke) and Organization settings (name and time zone; read-only below admin).
  - Shell: org switcher, user box with sign out, and an unverified-email banner with resend.
  - Protected routes, with `?next=` limited to same-site paths.
  - API client: in-memory access token, refresh cookie, a single-flight refresh that is also serialised across tabs, and one retry after a 401.
  - TanStack Query for server data.

**Verified on this machine**
- `make check` exits 0:
  - ruff is clean.
  - mypy strict found no issues in 66 files.
  - pytest: 112 passed. The 70 new API tests cover:
    - a role matrix of 9 endpoints × 5 roles;
    - cross-tenant attempts returning 404;
    - RLS blocking raw SQL without org context, cross-org inserts and updates, and audit deletes;
    - refresh rotation and reuse detection, logout and password reset revocation;
    - rate limits;
    - invitation expire, revoke, re-issue and email mismatch.
  - vitest: 18 passed (route guards, login, onboarding redirect, 401 refresh and retry, open-redirect guard, team page by role, verify banner).
- `make up` exits 0 with every service healthy, and `migrate` applied 0002.
- A live curl run against the stack:
  - register → verify (link from the api log) → invite → preview → the invitee registers and accepts.
  - The invitee's memberships show both orgs.
  - Selecting another user's org returns 404, and a manager calling an admin endpoint gets 403.
  - Refresh through the cookie works, with `HttpOnly; Secure; SameSite=strict; Path=/api/v1/auth` and CORS credentials for `http://localhost:5173`.
  - The audit log shows masked emails.

**Not verified / remaining**
- **The web screens have not been clicked through in a real browser**; they are covered by component tests and the API flow by curl. Please try them in Chrome or Firefox. Safari needs `COOKIE_SECURE=false` locally (ADR 0005).
- No real email provider (out of scope). Links appear in `make logs S=api`.
- The open items in ADR 0005: RDS and FORCE RLS for data migrations, the last-owner race, forgot-password timing, and UUIDv4 instead of v7.
- CI has still not run on GitHub (no commits or remote).
- Two test accounts from the live run exist in the local database: `owner.e2e@example.com` and `ravi.e2e@example.com`.

**Verify**
```
make up
make check
# Browser: http://localhost:5173 → Create account → make logs S=api → open the verify link
# → Team → invite a second email → open the invite link in a private window → create that account → Join
```

## Phase 1 log (2026-11-29)

**Built**
- **Monorepo:** a uv workspace (one `uv.lock`) with `apps/api`, `apps/worker`, `apps/voice-engine`, `apps/web`, `packages/shared-schemas`, and `infra/docker`.
- **shared-schemas:** a `BaseServiceSettings` class (pydantic-settings, env only), JSON logging with a request-ID ContextVar, health and readiness contracts, and a Sentry helper with restricted data collection.
- **api:**
  - FastAPI app factory, `/health`, `/ready` (Postgres + Redis, 503 on failure), and `/api/v1/system/status`, which also checks the voice-engine.
  - Request-ID middleware with an access log, the `{error:{code,message,details,request_id}}` envelope for 404, 422, AppError and 500, CORS, and OpenAPI at `/api/v1/docs`.
  - SQLAlchemy 2 async engine and session dependency, a `Base` with a UUID PK mixin and a created/updated timestamp mixin, and Alembic (async) with migration `0001`, which installs the pgcrypto and vector extensions.
  - An S3-compatible `ObjectStorage` (MinIO and S3 via env, presigned URLs of at most 1 h, key validation).
- **worker:** a Celery app on Redis (acks late, reject on worker lost, prefetch 1, visibility timeout), a real `worker.ping` task, request-ID propagation through message headers into task logs, and a beat heartbeat schedule.
- **voice-engine:** FastAPI `/health`, `/ready` (Pipecat version, session capacity, draining → 503), a session registry, and `/ws/plivo`, which accepts and closes with code 1013. Pipecat 1.17.0 is installed.
- **web:** React 19, Vite 8, TypeScript 6 and Tailwind 4, with a sidebar shell, a router, light/dark/system theme tokens, an API client (base URL from `VITE_API_BASE_URL`, request IDs, error envelope), and a status page with loading, error, degraded and healthy states plus a 15 s refresh.
- **Docker:**
  - A multi-stage, non-root Python image per service and an unprivileged nginx web image.
  - Compose with Postgres (pgvector), Redis, MinIO (Chainguard build) and bucket init, plus api, worker, beat, voice-engine and web, all with healthchecks.
  - `tools` and `web-tools` containers for checks.
- **Makefile:** `up`, `down`, `logs`, `migrate`, `test`, `lint`, `typecheck`, `fmt`, `tunnel` and `check`.
- **CI:** GitHub Actions (`.github/workflows/ci.yml`) for Python (ruff, mypy strict, pytest with Postgres and Redis service containers, pip-audit), web (eslint, tsc, vitest, build, npm audit) and Docker image builds.
- **Docs:** ADR 0004, `runbooks/local-tunnel.md` and `README.md`. ADR 0001 closes Phase 0.5.

**Verified on this machine**
- `make up` exits 0 with all 8 long-running services healthy.
- `make migrate` → `0001` applied.
- Lint: `ruff check` and `ruff format --check` are clean, and so is eslint.
- Type checks: `mypy --strict` found no issues in 38 files, and `tsc` passes.
- Tests: pytest 42 passed (real Postgres and Redis; the worker tests use a real in-process worker); vitest 7 passed.
- Live checks:
  - `/ready` returns ok.
  - `/api/v1/system/status` shows the api and voice-engine as ok, and an incoming `X-Request-ID` is echoed back.
  - A worker ping from inside a container returns, and its JSON log line carries the caller's request ID.
  - MinIO put/get/delete works, and anonymous reads get 403.
  - CORS allows `http://localhost:5173`.

**Not verified / remaining**
- GitHub Actions has not run: the repo has no commits and no remote. You need to commit and push.
- `make tunnel` is written but **not run**. It would expose unauthenticated services publicly, and the free-plan limit on two simultaneous ngrok endpoints is UNVERIFIED.
- The status page was checked by its tests and by HTTP 200 on `/status`, not by eye in a browser.
- `pip-audit` and `npm audit` run only in CI.
- Sentry is wired but untested with a real DSN.
- Local MinIO floats on the Chainguard `:latest` tag (ADR 0004).

**Verify**
```
make up && make migrate
make check                 # lint + typecheck + test
open http://localhost:5173 # status page: api + voice-engine healthy
```

## Phase 0.5 log (2026-11-29)

Spike in `spikes/plivo-pipecat/`. It covers:
- a Plivo-protocol synthetic caller and a browser web-call page;
- per-call stereo recordings and per-turn latency CSV;
- Claude (Haiku/Sonnet/Opus) and Sarvam LLMs, Sarvam STT, and Bulbul v4-flash TTS;
- a real-estate lead-callback agent demo.

See [ADR 0001](decisions/0001-voice-vendors.md) for results, the missed latency target and what is still unverified (no real PSTN call).

## Phase 0 log (2026-11-25)

**Built (documents only, no application code):**
- `docs/architecture.md`, `data-model.md`, `call-lifecycle.md`, `api-contract.md`, `repo-structure.md`, `frontend-map.md`, `voice-engine.md`, `telephony.md`, `compliance.md`, `aws.md`, `external-services.md`, `risks.md`, `progress.md`, and `decisions/0000-phase0-verification-log.md`.
- `MASTER_PROMPT.md` and `PHASE_PROMPTS.md` were copied into `docs/`.

**Key findings that change the master prompt:**
1. Consent: 6 months is the UCC proof window, not the consent expiry. Service-ongoing consent is valid for 7 days.
2. 160-series is BFSI-only. Non-BFSI service/transactional calls use landline numbers.
3. A2P/AI declaration and calling hours are not documented by Plivo. TRAI's 2026 Third Amendment needs to be read.
4. Plivo India default limits are 2 CPS and 50 concurrent calls. 140/160 numbers have separate allocations.

**Added 2026-11-25:** single-server pilot option (`aws.md` §5, `decisions/0003-pilot-single-server.md`, risks D12). Proposed, awaiting approval.
