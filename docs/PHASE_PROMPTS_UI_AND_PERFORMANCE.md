# Vakta — next phases: competitor benchmark, UI, parity features, tone & performance

Continues `PHASE_PROMPTS.md` (Phases 0–10 done). Same rules: paste the **Session starter** first, one phase per session, don't start the next phase until acceptance passes.

**Benchmark competitor:** Outpero (app.outpero.com), 27 screenshots reviewed 3 Dec 2026.
**Rule:** use Outpero as the feature checklist, never as a design to copy. Vakta keeps its own name, colours, logo, icons, layout details, illustrations and wording. No Outpero names (e.g. "Swara", "Outpero Special", their voice codes) anywhere in Vakta.

Order: **Phase 11** (benchmark + new UI shell on its own port) → **Phase 12** (parity features) → **Phase 13** (tone & performance engine) → **Phase 14** (tone/performance screens + coaching) → **Phase 15** (switch over + deploy at app.vakta).

---

## A. Outpero feature inventory (from screenshots)

| # | Area | What Outpero has |
|---|---|---|
| 1 | Account setup | 3 fields: name, business name, mobile (+91); "never for marketing" note |
| 2 | First-run choice | "Guide me step by step" vs "I've done this before → Hire now"; "nothing calls a real customer until you say so" |
| 3 | Guided tour | 8-step spotlight tour of sidebar + home; "Take the tour" in top bar; per-page tours (agent page has its own 8 steps) |
| 4 | Setup checklist | Floating progress ring (1/6, 2/6) + bottom bar "Step 3 of 6 — Test call, then publish → Do it" |
| 5 | App shell | Sidebar groups: AI Employees (Your team, Hire), Results (Leads, Conversations, Performance), Calling (Campaigns, Instant leads, Incoming calls), Workspace (Numbers & channels); org switcher; ⌘K search; collapse sidebar; "Prefer the old look? Open the old app" |
| 6 | Top bar | Live "0 on calls · 0.0/min", Take the tour, docs, dark mode, notifications (badge) |
| 7 | Credits | Sidebar card: balance + "≈ 7–10 min of calls" + Add credits; prepaid, per-minute |
| 8 | Floating helpers | Support button + AI assistant button |
| 9 | Home = agent builder | Big prompt box "What should your first AI employee do?" + language picker (English/Telugu…) + "Natural spoken" toggle + mic dictation + Templates button |
| 10 | Mode | Instant (call new leads in seconds) / Bulk (list) / Inbound (answer calls) |
| 11 | Templates | Industry cards with images: BFSI, Real estate, Coaching & tuition, more |
| 12 | Builder wizard | 5 steps, skippable, "Skip all and build": next action (meeting/callback/info/visit/other) → fields to collect (auto-suggested chips + custom) → objection reply for "too expensive" → never-say rules (chips + free text) → Build |
| 13 | Build progress | "Reading your brief → details → planning the call → choosing a voice" |
| 14 | Agent header | Name, Draft badge, role, mode, voice + language, credits used; Published toggle; View results, Rehearse, Test call, Publish, ⋯ |
| 15 | Agent tabs | Overview, Instant, Call script, Training, Actions, Outcomes, Voice, Settings |
| 16 | Call script | Opening line spoken word-for-word (native script, variables like {Lead Name}), numbered steps, char counter 2,430/40,000, "Telugu enhance", copy/paste, strictness (Flexible…), pre-call variables |
| 17 | Voice/text script editor | Assistant panel: tap mic and say a change, or type; suggestion links; Update script; undo |
| 18 | Instant tab | "Needs a phone number" banner + Get a number; lead sources (ads, forms, CRM); lead activity + "Call a number"; calling rules: wait-before-calling seconds, calling window (India time), outside-hours behaviour (Call later / Hold / Don't call), retries if no answer, calling days Mon–Sun |
| 19 | Training | "Tell it something" by text, photo or voice note (priced per teach); knowledge list split into Facts / Rules with search + filter; "Try it (text)" chat (₹0.20/msg); shows what callers asked that it couldn't answer |
| 20 | Actions | API actions master switch; WhatsApp via Interakt, AiSensy, Meta Cloud API, other; Google Calendar booking; Custom API; saved credentials |
| 21 | Outcomes | Editable label definitions (Qualified, Interested, Callback, Not interested); capture fields table (all free text); post-call webhooks (every call / filter) |
| 22 | Voice | Primary language + also-speaks (English, Hindi, Tamil, Kannada, Malayalam, Marathi); voice library with search, language/mood/gender filters, premium (₹6.8/min) vs standard (₹5/min), play samples, favourites; ambient background sound (office, call centre, café, quiet room, retail…) |
| 23 | Test call | Pre-call modal: it's an AI, knows only what you told it, version one; must tick "I understand"; rings your phone; uses credits |
| 24 | Leads & Results | KPI tiles (total, qualified…), search incl. captured info, filters (channel, employee, source, date), group by interest level (kanban columns), lead cards with captured chips + hot 🔥 |
| 25 | Lead drawer | Calls, talk time, credits, channels; known info grid; notes; call history with summary + extracted chips; Call back |
| 26 | Instant leads page | Tabs Activity / Analytics / Queue / Sources; hot leads "follow up now"; lead call log table with filters, column chooser, export; Send a test lead; Connect a source |
| 27 | Call drawer | Recording player + download; source, handled-by; summary; insights: talk ratio (by lines), recommended next step; extracted details; Call back, Add note, Share summary; outcome editable via dropdown |

**Not seen yet (no screenshots):** Overview/Settings agent tabs, Rehearse, Conversations, Performance, Campaigns, Incoming calls, Numbers & channels, billing/credits purchase, org settings/team. Phase 11 must design these from Vakta's own spec, not guess Outpero's.

**Weak spots in Outpero worth beating (visible in screenshots):**
- Captured fields are all free text; meeting time shows raw ISO `2026-12-04T14:00:00`, budget has no currency.
- Talk ratio is measured "by lines spoken", not time; no tone, no sentiment trend, no evidence quotes, no confidence.
- No visible transcript synced to audio in the call drawer (only summary + recording).
- Draft/Publish only — no version history, diff or rollback visible.
- Knowledge is facts/rules snippets — no document upload with citations.
- Test calls cost credits and need your phone.
- Compliance only as calling window; no consent/DND/opt-out/number-series visibility.
- Outcome definitions are long prose prompts users must edit.

---

## B. How Vakta surpasses it (design targets)

1. **Trust & compliance built in:** every lead shows consent status + expiry, DND, opt-out; campaign start shows a pre-flight checklist (KYC, A2P declaration, number series, calling window) with reasons why a contact is blocked.
2. **Better call review:** transcript synced to recording (click to seek), tone timeline, evidence quotes with confidence, human corrections, audit of who listened.
3. **Agent performance + tone** (Phases 13–14): scorecard per call, version A/B compare, coaching suggestions.
4. **Versioning:** version history, side-by-side diff, rollback, "which version handled this call".
5. **Real knowledge base:** PDFs/DOCX/URLs + facts/rules + "questions it couldn't answer" inbox → one click to teach; answers cite the source.
6. **Free browser test call** (WebRTC) + phone test call; rehearse with simulated customer personas (angry, price-sensitive, Telugu–English mix).
7. **Typed capture fields:** text, number, currency (₹), date/time, phone, email, choice list, yes/no — validated and formatted in the UI; usable in filters and exports.
8. **Code-mixed language** as a first-class option (Telugu–English, Hindi–English), plus UI available in English, Telugu and Hindi.
9. **Script editor with preview:** voice or text change request → shows a diff of the script before applying, not just undo.
10. **Transparent cost:** per call breakdown (telephony, STT, LLM, TTS) and projected cost before starting a campaign.
11. **Live operations:** campaign live view with concurrency, queue, hang-up reasons, pause/stop.
12. **Faster & accessible:** keyboard-first, ⌘K actions (not just search), WCAG AA, works on mobile for managers checking leads.

---

## PHASE 11 — Benchmark audit + new UI shell (separate port)

```
PHASE 11 — BENCHMARK AUDIT AND NEW UI SHELL

Inputs: docs/benchmark/outpero-inventory.md (copy section A and B of
claude/PHASE_PROMPTS_UI_AND_PERFORMANCE.md into it) and docs/benchmark/screens/ (screenshots).
Outpero is a feature checklist only. Do NOT copy its visual design, colours, logo, illustrations,
copy text, product names or voice names. Vakta has its own brand.

Step 1 — Gap table (docs/benchmark/gap-analysis.md):
For every row in the inventory, inspect the Vakta repo and mark:
  HAVE (equal) | HAVE-WEAKER | MISSING | AHEAD, with file/endpoint evidence.
Then list backend work needed for each MISSING item (this feeds Phase 12).
Stop and show me the table.

Step 2 — Brand & direction (docs/ui/brand.md):
Propose 2 visual directions for Vakta (name, mood, typography, colour palette with light/dark,
icon set, illustration style, density, motion). Must be clearly distinct from Outpero (no purple-on-
dark gradient hero, no similar wordmark). Make a Vakta wordmark (text-based is fine).
Stop and wait for my choice.

Step 3 — New web app side by side:
- Create apps/web-next (React + Vite + TS + Tailwind) running on port 5174. Old apps/web stays on
  5173 untouched. Same API (PUBLIC_API_URL); add 5174 to API CORS allow-list for local.
- docker-compose: add service web-next; Makefile targets web-next-dev, web-next-build.
- Design tokens (CSS vars + Tailwind theme), light/dark, semantic colours for outcome, intent,
  sentiment, tone, compliance status, used identically everywhere.
- Component kit with Storybook: Button, Input, Select, Combobox, Checkbox, Switch, SegmentedControl,
  Chip/ChipInput, Badge, StatusPill, Card, StatTile, Tabs, Dialog, ConfirmDialog, Drawer (right-side
  detail panel), Toast, Tooltip, DropdownMenu, DataTable (server sort/filter/paginate, column chooser,
  export, saved views), FilterBar, DateRangePicker, Kanban, Stepper/Wizard, Skeleton, EmptyState,
  ErrorState, PageHeader, AudioPlayer (waveform, speed, download), TranscriptView (synced, seek),
  Timeline, ChartCard (Recharts), VoiceCard (play sample), Spotlight tour, Checklist widget,
  CommandPalette (navigate + actions).
- App shell: sidebar groups Agents / Results / Calling / Workspace; org switcher; ⌘K; collapse;
  top bar with live calls + spend/min (from existing live WebSocket), help, theme, notifications;
  wallet/credits card; "Use old app" link to 5173 during transition.
- i18n scaffolding (react-i18next) with en, te, hi; all strings through it from day one.

Step 4 — Rebuild existing Vakta screens on the kit (real API data only):
Overview, Agents list, Agent page (tabs), Knowledge, Contacts + import, Campaigns list/wizard/live,
Calls list, Call detail (drawer + full page), Follow-ups, Analytics, Integrations, Billing/Usage,
Settings, Team, Compliance settings, Auth + onboarding.

Quality gates: axe-core zero serious/critical; keyboard path through builder wizard, campaign
wizard and call drawer; Playwright visual snapshots light/dark, desktop/mobile; Lighthouse ≥ 85 on
Overview and Leads; route code-splitting; virtualised tables > 200 rows; no mock data in pages.
Report: gap table, screenshots of every page (docs/ui/after/), list of screens still on old app.
```

**Done when:** gap table approved, brand chosen, web-next on :5174 covers every existing Vakta screen with real data.

---

## PHASE 12 — Feature parity (+ surpass) with Outpero

```
PHASE 12 — PARITY AND SURPASS FEATURES

Build every MISSING / HAVE-WEAKER item from docs/benchmark/gap-analysis.md, backend + web-next
screens, keeping all compliance gates. Verify every third-party API (Meta lead ads, WhatsApp
providers, Google Calendar, payment) against current official docs → docs/decisions/.
Ask me before adding any paid vendor.

1. Onboarding & guidance
   - Account setup (name, business, mobile, OTP verify), first-run choice (guided vs expert).
   - Spotlight tours per page (data-driven, skippable, resumable, re-open from top bar).
   - Setup checklist (create agent → test call → publish → number → leads/contacts → first live
     call) with progress ring; state stored server-side per user.
2. Describe-to-agent builder
   - Home prompt box: describe the job by text or mic (STT), language + "natural/code-mixed"
     option, mode (Instant / Campaign list / Inbound).
   - Industry templates (BFSI, real estate, education, healthcare clinics, D2C, IT services…)
     stored as seed data; own images/illustrations (licensed or generated, not Outpero's).
   - Wizard (skippable): next action, fields to collect (LLM-suggested + custom, typed),
     objection replies, never-say rules → LLM generates a draft agent config (script steps,
     opening line, outcomes, fields, voice) as a NEW DRAFT version. Progress screen with real steps.
3. Agent page tabs: Overview (health, versions, stats), Leads/Trigger rules, Script, Knowledge,
   Actions, Outcomes, Voice, Versions, Settings.
   - Script: opening line + steps + variables + strictness; char limit; language enhance.
   - Script assistant: voice or text change request → LLM proposes edit → show diff → apply/undo.
   - Versions: history, diff between any two, rollback (creates new version), publish toggle.
4. Knowledge/Training: teach by text, photo (OCR/vision), voice note (STT), documents (existing),
   facts vs rules typing, search/filter, "Try it" text chat with retrieved sources shown,
   "Couldn't answer" inbox from real calls → one click to add a fact.
5. Instant leads (call new leads in seconds)
   - Lead sources: generic signed webhook, website form snippet, CSV/Sheets, Meta Lead Ads
     (only if verified + approved). Consent text captured with the lead; no consent → no call.
   - Rules: wait-before-calling, calling window + days, outside-hours (call later / hold / don't
     call), retry count + gap, all through the existing compliance gate and dispatcher.
   - Page tabs: Activity (hot leads, call log with filters/columns/export), Analytics, Queue,
     Sources; "Send a test lead".
6. Outcomes & capture: outcome labels with short editable definitions + examples; typed capture
   fields (text, number, currency, date/time, phone, email, choice, yes/no) with validation and
   formatted display; post-call webhooks with event filters (existing outbound webhooks).
7. Actions: Google Calendar booking (real slots), WhatsApp send via a provider interface
   (implement one provider I approve), custom HTTP action with saved encrypted credentials,
   master on/off switch, per-action logs.
8. Voice: language + also-speaks, voice library from our TTS vendors with search, filters
   (language, gender, style), sample playback, favourites, price tier per minute; optional
   ambient background sound (mixed in voice-engine, volume capped, never masking disclosure).
9. Testing: browser test call (WebRTC, no telephony credits) + phone test call with pre-call
   acknowledgement modal; Rehearse with simulated customer personas (LLM customer vs agent,
   text or voice), saved as test runs.
10. Leads & results: leads list + kanban grouped by interest/outcome, captured-info search,
    filters, lead drawer (known info, consent status, notes, call history, call back via
    compliance gate), hot leads, share summary (copy / WhatsApp / email).
11. Inbound calls: Plivo inbound number → Answer URL → same voice pipeline; inbound log.
    Verify Plivo inbound + India rules first; stop and ask if anything blocks.
12. Numbers & channels: list numbers, series/category, verification status, assign to agent,
    request a number flow (manual KYC steps documented, no fake automation).
13. Wallet/credits: prepaid balance in ₹ + "≈ minutes left" from real average cost, top-up via
    payment provider (after my approval), low-balance alerts, campaigns pause at zero.
14. Top bar live meter: calls in progress + ₹/min burn from live data.

Tests: builder produces valid draft versions (schema), diff/rollback, typed field validation,
instant-lead consent rule (no consent → blocked with reason), outside-hours behaviours, retry
limits, wallet blocks dispatch at zero, webhook/action signatures, tenant isolation on all new
endpoints, tours/checklist state.
Manual: full run — describe agent in Telugu → wizard → browser test → phone test → publish →
send test lead → call within N seconds → lead appears with typed fields → call back.
```

**Done when:** every inventory row is HAVE or AHEAD in the gap table, with tests.

---

## PHASE 13 — Call tone and agent performance engine (backend)

```
PHASE 13 — CALL TONE ANALYSIS AND AGENT PERFORMANCE ENGINE

Goal: for every completed call, measure (a) how the CUSTOMER sounded and how it changed, and
(b) how well the AI AGENT performed, with explainable, versioned, evidence-backed scores.
Everything is an AI estimate and labelled as such.

Step 0 — Verify (docs/decisions/0010-tone-analysis.md):
- Per-leg audio: Plivo dual-channel recording, or capture caller/agent tracks in voice-engine
  and upload at call end. Recommend one; I approve.
- Compare 2–3 speech-emotion options (open-source SER models in the worker vs a hosted API):
  languages actually evaluated (en, hi, te, code-mixed), 8 kHz support, labels, cost, latency,
  licence, data retention. Mark unverified items UNVERIFIED.
- SER on Telugu/Hindi phone audio is expected to be weak: fuse acoustic + transcript signals,
  never audio emotion alone.
- docs/compliance.md: tone inference = personal data processing; purpose, disclosure wording,
  retention, org-level switch DEFAULT OFF until I confirm the legal position.

Tone (customer):
- Worker task analyze_tone(call_id) after transcription.
- Per caller turn: pitch mean/variance, energy, speech rate, pauses, overlaps; SER label+score;
  LLM text tone (frustrated, confused, interested, hesitant, satisfied, annoyed, neutral) + quote.
- Deterministic fusion rules (code) → per-turn tone {label, confidence}; call level: tone_start,
  tone_end, tone_shift (improved|same|worsened), peak_negative (timestamp+reason), dominant tone,
  escalation flag.
- Tables: call_tone_segments, call_tone_summary, corrections.

Agent performance:
- Deterministic metrics: talk/listen ratio BY TIME, avg + p95 response latency, dead-air seconds,
  agent-interrupted-customer count, customer barge-ins, longest monologue, disclosures spoken,
  objective reached, tool-call success, knowledge used when asked, silence re-prompts, clean end.
- LLM rubric 1–5 with evidence segment refs: greeting & disclosure, understood need, answer
  accuracy vs knowledge (flag unsupported claims = possible hallucination), objection handling,
  empathy/tone matching, clarity & brevity, language handling (code-mixed), closing & next step,
  never-say rule violations.
- Overall score 0–100 from a versioned weighted formula in code (not from the LLM).
- Aggregates per agent_version / campaign / language / day; A/B compare two versions with sample
  sizes and significance (two-proportion z-test for conversion, Mann–Whitney for scores),
  "not enough data" below minimum N.
- APIs: GET /calls/{id}/tone, GET /calls/{id}/performance, POST corrections,
  GET /analytics/performance, GET /agents/{id}/versions/compare?a=&b=.
- Eval: extend Phase 7 eval script → docs/evals/tone-performance.md.
- Usage: SER compute + tokens into usage_records.

Tests: metrics vs fixture transcripts; fusion rule table; score formula; schema retry; corrections
never overwrite AI values; tenant isolation; switch OFF = nothing processed or stored.
Manual: 10+ real test calls (en/hi/te), incl. one frustrated and one interested caller.
```

---

## PHASE 14 — Tone & performance screens + coaching loop

```
PHASE 14 — TONE AND PERFORMANCE UI + COACHING

Build in web-next with the Phase 11 kit and Phase 13 APIs.
- Call drawer/page "Tone & performance" tab: tone band under waveform (click to seek), markers
  (peak negative, barge-ins, dead air, objections, rule violations), start → end tone with
  shift arrow + confidence, scorecard (overall, rubric with evidence quotes that seek audio,
  metrics with plain-language explanations and target ranges), hallucination flags highlighted
  in transcript, inline corrections. "AI estimate" label everywhere.
- Performance page (Results → Performance): KPIs (avg score, conversion, positive tone-shift %,
  latency, dead air/call), score trend, rubric by version, tone-shift distribution, score vs
  conversion, breakdown by language, best/worst calls, version compare with significance.
- Campaign live view + Instant leads analytics: rolling tone mix and avg performance.
- Coaching: "Suggest improvements" reads lowest-scoring calls' evidence and proposes script/
  config edits as a diff on a new draft (never auto-applied); weekly digest notification/email.
- Filters: date, campaign, agent, version, language, outcome, tone shift.
- Permissions per Phase 8; recording/evidence access audited.
Tests: numbers match API fixtures; corrections reflected; small-sample states; axe + visual
snapshots; role tests.
```

---

## PHASE 15 — Switch over and deploy app.vakta

```
PHASE 15 — SWITCH TO NEW UI AND DEPLOY

- Confirm every route from apps/web exists in apps/web-next (checklist in report).
- Locally: web-next on 5174 passes full E2E journey (Phase 12 manual run + campaign + inbound).
- Rename: apps/web → apps/web-legacy (kept one release behind a link), apps/web-next → apps/web.
- Deploy via existing Phase 10 pipeline: S3 + CloudFront for app.vakta.<domain> (domain + ACM cert
  in IaC), API CORS updated, CSP headers, cache rules (index.html no-cache, hashed assets long
  cache), Sentry release + source maps.
- Smoke tests on staging, then prod after my approval. Rollback = previous CloudFront origin path.
```
