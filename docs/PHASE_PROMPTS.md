# Phase-wise prompts — AI Calling SaaS Platform

## How to use these prompts

1. Save `MASTER_PROMPT.md` in the repo at `docs/MASTER_PROMPT.md`. It is the long-lived spec. Every phase prompt below refers to it.
2. Run **one phase per session**. Paste the **Session starter** first, then the prompt for that phase.
3. Don't start the next phase until the current phase's acceptance criteria pass and you've read its report.
4. **Local first:** Phases 0–9 and the local release gate run only on your machine (Docker Compose + MinIO + a cloudflared/ngrok tunnel for Plivo). AWS starts at Phase 10, and only after the local release gate passes.
5. If the agent proposes changing a fixed decision (Plivo, Pipecat, AWS ap-south-1, Postgres, Celery…), it must write it up in `docs/decisions/` and wait for your approval.

---

## Session starter (paste at the top of every session)

```
Read docs/MASTER_PROMPT.md, docs/progress.md and docs/decisions/ before doing anything.
Inspect the current repository state. Summarise in 5 lines what exists and what phase we are in.
Then do ONLY the phase described below. Do not start later phases.
Follow the engineering standards in the master prompt. Do not invent provider APIs: verify against
current official docs and record what you verified (link + date) in docs/decisions/.
At the end: run tests, lint (ruff/eslint), type checks (mypy/tsc), fix failures, update
docs/progress.md, and report: built, remaining issues, exact files changed, commands to verify.
```

---

## PHASE 0 — Discovery and architecture (documents only, no app code)

```
PHASE 0 — DISCOVERY AND ARCHITECTURE

Goal: produce the architecture package that every later phase builds on. Write documents only.

Deliver in docs/:
1. architecture.md — product overview; the 3 services (api, voice-engine, worker) + static web;
   responsibilities and boundaries; Mermaid system diagram (React, CloudFront/S3, ALB, FastAPI api,
   Celery worker + beat, Pipecat voice-engine, Postgres+pgvector, Redis, S3, Plivo, STT/LLM/TTS vendors).
2. data-model.md — Mermaid erDiagram for every entity in master prompt §7, key relationships,
   unique constraints (one active call per campaign_contact, webhook dedupe key), indexes, RLS plan.
3. call-lifecycle.md — Mermaid state diagram for the call state machine (§8) with every allowed
   transition, and a Mermaid sequence diagram of the outbound flow:
   React → FastAPI → Postgres → Celery → Plivo Make Call → Answer URL → <Stream> XML →
   Plivo WebSocket → Pipecat (VAD→STT→LLM→TTS) → hangup → webhooks → analysis → dashboard.
4. api-contract.md — /api/v1 endpoint list per module with method, path, role required,
   request/response schema names; internal voice-engine ↔ api endpoints; Plivo answer/hangup/
   recording webhook endpoints; WebSocket channels.
5. repo-structure.md — full monorepo tree (master prompt §9) with one line per folder.
6. frontend-map.md — pages, routes, main components, shared UI kit list.
7. voice-engine.md — Pipecat pipeline design, provider interfaces for STT/LLM/TTS, tool calls,
   barge-in, silence/duration handling, graceful shutdown, per-turn latency metrics.
8. telephony.md — TelephonyProvider interface, PlivoProvider design, webhook verification,
   dedupe, out-of-order handling, reconciliation job, CPS + concurrency limits.
9. compliance.md — India checklist (KYC, A2P declaration, 140/160/landline series by call
   category, DLT IDs, consent with expiry, DND, opt-out, calling windows, AI + recording
   disclosure, DPDP retention/deletion). Each item: status = pending.
10. aws.md — ap-south-1 deployment diagram, environments, IaC choice (compare Terraform vs CDK,
    recommend one), cost estimate with explicit assumptions: 3 scenarios (pilot 100 calls/day,
    1,000/day, 10,000/day; 3 min avg), AWS + Plivo + STT + LLM + TTS per minute.
11. external-services.md — every account, credential and env var needed, who provides it,
    and which phase needs it.
12. risks.md — risks, unknowns, decisions needing my input, each with options + recommendation.
13. progress.md — phase tracker.

Rules: no application code. Mark anything not verified from official docs as "UNVERIFIED".
Stop after delivering and list the decisions you need from me.
```

**Done when:** all 13 docs exist, Mermaid diagrams render, and you've answered the open decisions.

---

## PHASE 0.5 — Voice spike (de-risk before building the platform)

```
PHASE 0.5 — PLIVO + PIPECAT VOICE SPIKE

Goal: prove that a real outbound phone call through Plivo + Pipecat sounds natural and meets the
latency target, and choose STT/TTS vendors. This is throwaway code in spikes/plivo-pipecat/ only.

Build:
- spikes/plivo-pipecat/ with its own pyproject/requirements, .env.example, README.
- FastAPI app with:
  - POST /answer → returns Plivo XML <Stream bidirectional="true" keepCallAlive="true"
    contentType=CONFIGURABLE> pointing to wss://<PUBLIC_HOST>/ws
  - POST /hangup → logs Plivo hangup payload
  - WS /ws → reads Plivo start event (stream_id, call_id), builds Pipecat pipeline:
    FastAPIWebsocketTransport + PlivoFrameSerializer + SileroVADAnalyzer,
    STT → LLM context → LLM → TTS, with interruptions enabled.
- scripts/call.py → places one outbound call via Plivo REST API to a number from .env.
- Simple test agent prompt: polite assistant that greets, says it is an AI, asks 3 questions, ends.
- Per-turn latency logging to CSV: vad_stop, stt_final, llm_first_token, tts_first_byte,
  first_audio_out, total. Use Pipecat metrics/observers where available.
- Config switch for audio format: audio/x-mulaw;rate=8000 vs audio/x-l16;rate=16000.
- Config switch for at least 2 STT and 2 TTS providers (verify each supports streaming and
  the languages English, Hindi, Telugu before choosing candidates).
- Local exposure instructions (ngrok or cloudflared) in README.

Run and report:
- Test calls ONLY to my own consenting test numbers.
- Matrix: each STT × TTS × audio format × language (en, hi, te, code-mixed te-en).
- Table: p50/p95 latency per combination, transcription quality notes, voice naturalness notes,
  barge-in works yes/no, estimated cost per minute.
- Recommendation of default vendors + fallback, written to docs/decisions/0001-voice-vendors.md.

Target: p50 < 1.0 s, p95 < 1.6 s end-of-speech → first agent audio.
Do not build anything outside spikes/. Stop and wait for my approval.
```

**Done when:** you've made a real call, the latency table exists, and you've approved the vendor choice.

---

## PHASE 1 — Project foundation

```
PHASE 1 — PROJECT FOUNDATION

Goal: a working monorepo skeleton where every service starts, connects to its dependencies,
and passes CI. No business features yet.

Build:
- Monorepo per docs/repo-structure.md: apps/api, apps/voice-engine, apps/worker, apps/web,
  packages/shared-schemas, infra/docker, docs.
- Python tooling: uv (or poetry — pick one, justify), ruff, mypy (strict for app code), pytest,
  pytest-asyncio. Shared base config via pydantic-settings; all settings from env vars.
- apps/api: FastAPI app factory, /health (liveness) and /ready (checks Postgres + Redis),
  request-ID middleware, structured JSON logging, consistent error envelope, CORS config,
  OpenAPI at /api/v1/docs, versioned router /api/v1.
- Database: SQLAlchemy 2.x async engine + session dependency, Base model with UUID PK and
  created_at/updated_at mixin, Alembic configured with an initial empty migration.
- apps/worker: Celery app with Redis broker, beat schedule placeholder, one real "ping" task,
  task logging with request IDs.
- apps/voice-engine: FastAPI app with /health and /ready, Pipecat installed, empty /ws/plivo
  route that accepts and closes (real pipeline comes in Phase 6).
- apps/web: React + Vite + TypeScript + Tailwind, app shell with sidebar layout, router,
  light/dark theme tokens, API client with base URL from env, a status page calling /health.
- Docker: Dockerfile per service (multi-stage, non-root user), docker-compose.yml with
  postgres (pgvector image), redis, minio (+ bucket init), api, worker, beat, voice-engine, web;
  healthchecks; volumes; .env.example documenting every variable.
- Storage client: S3-compatible wrapper (boto3) configured by env (endpoint URL, bucket, keys) so
  MinIO locally and AWS S3 later need no code change.
- Tunnel: docs/runbooks/local-tunnel.md + `make tunnel` (cloudflared or ngrok) exposing api and
  voice-engine on HTTPS/WSS; PUBLIC_API_URL and PUBLIC_VOICE_WS_URL env vars used everywhere a
  public URL is needed (Answer URL, webhooks, <Stream> URL).
- No AWS resources or AWS credentials in this phase.
- Makefile: up, down, logs, migrate, test, lint, typecheck, fmt.
- GitHub Actions: lint + typecheck + test for Python and web on every PR.
- Sentry SDK wired but disabled when DSN is empty.
- Tests: health/ready endpoints, settings loading, Celery ping task, DB session fixture
  using a test database.

Out of scope: auth, any business tables, real Pipecat pipeline, AWS.

Acceptance: `make up` starts everything healthy; `make migrate` runs; `make test lint typecheck`
pass; web status page shows api + voice-engine healthy.
```

---

## PHASE 2 — Auth, organisations, multi-tenancy

```
PHASE 2 — AUTH AND MULTI-TENANCY

Goal: secure login and strict organisation isolation that every later module relies on.

Build (apps/api/modules/auth, organizations, members, audit):
- Tables + migrations: users, organizations, organization_members, invitations, audit_logs,
  refresh_tokens (or token family table).
- Password hashing with Argon2 (argon2-cffi). Password policy validation.
- JWT access token (short-lived) + rotating refresh token (httpOnly secure cookie), refresh reuse
  detection, logout/revoke.
- Email verification and password reset flows: signed single-use tokens; email sender behind an
  interface with a console/dev implementation (no real provider yet).
- Organisation create on signup; switch org; membership roles: owner, admin, manager, agent, viewer.
- Invitations: create, accept, expire, revoke.
- Authorization: dependency `require_role(...)` + `current_org` resolved from membership, never
  from client-supplied org ID alone.
- Tenant isolation: repository base class that always filters by organization_id; PostgreSQL
  RLS policies on tenant tables using a per-request `SET LOCAL app.current_org_id`.
- Audit log service: who, org, action, entity, before/after (no secrets/PII dumps), IP, request ID.
- Rate limiting on login, signup, reset (Redis).
- Web: login, register, verify email, forgot/reset password, onboarding (create org),
  team management (invite, change role, remove), org switcher, protected routes.

Tests (required): role matrix tests per endpoint; cross-tenant access attempts return 404/403;
RLS blocks raw queries without org context; refresh rotation and reuse detection; rate limits.

Out of scope: agents, contacts, billing.
```

---

## PHASE 3 — AI agents and knowledge base

```
PHASE 3 — AI AGENT MANAGEMENT AND KNOWLEDGE BASE

Goal: businesses can create, configure, version and test AI agents with a knowledge base.

Build:
- Tables: agents, agent_versions (immutable snapshot JSONB + typed columns for key fields),
  knowledge_documents, knowledge_chunks (pgvector embedding column + HNSW/IVFFlat index).
  (Local storage = MinIO via the Phase 1 storage client.)
- Agent fields per master prompt §5B, including language(s), voice, speaking speed, greeting,
  AI-identity and recording disclosure lines, max duration, silence timeout, end-call conditions,
  handoff rules, per-agent STT/LLM/TTS provider+model (choices from docs/decisions/0001).
- Versioning: draft is editable; POST /agents/{id}/publish creates a new immutable agent_version;
  published versions can never be updated (enforce in service + DB trigger or check).
- Prompt assembly module: builds the system prompt from an agent_version deterministically;
  unit-tested; versioned template.
- Knowledge: upload PDF/TXT/DOCX to object storage (MinIO locally),
  type + size limits, MIME sniffing; Celery task extracts text, chunks (configurable size/overlap),
  embeds via embedding provider interface, stores in knowledge_chunks. Manual FAQ entries also
  chunked/embedded. Status per document: uploaded, processing, ready, failed.
- Retrieval service: retrieve(org_id, agent_id, query, k) with tenant filter; exposed via
  internal API for the voice-engine tool call.
- Internal API for voice-engine: GET agent version config (signed service token), cached in Redis.
- Agent test console (web): text chat against the agent config using the conversation LLM
  (voice test comes in Phase 6), shows which knowledge chunks were retrieved.
- Web pages: agent list, agent creation wizard, agent config (tabs), version history,
  knowledge base management.

Tests: publish immutability; prompt assembly snapshots; upload validation rejects bad files;
retrieval never returns another org's chunks; Celery processing success/failure paths.

Out of scope: phone calls, campaigns.
```

---

## PHASE 4 — Contacts, compliance, campaigns

```
PHASE 4 — CONTACTS, COMPLIANCE AND CAMPAIGNS

Goal: consented contacts and campaigns that produce durable, compliant call jobs. No real dialing yet.

Build:
- Tables: contacts, contact_tags, contact_consent_records, contact_imports, suppression_list,
  phone_numbers (number, provider, series: 140 | 160 | landline, allowed_categories),
  org_compliance_profile (KYC status, A2P declaration status/date, DLT PE/TM IDs),
  campaigns, campaign_contacts, calls (initial), idempotency_keys.
- Contacts: CRUD, E.164 validation for India (phonenumbers lib), dedupe per org, tags,
  custom fields JSONB, status, timeline.
- Import wizard: upload CSV/XLSX → column mapping → preview with row-level validation errors →
  confirm → Celery import task → downloadable error report.
- Consent: records with purpose (promotional/service/transactional), source, captured_at,
  expires_at (validity period from config, verified against current TRAI rules), evidence ref.
- Suppression: org opt-out list; DND check behind an interface (real provider/DLT integration
  only after verifying what is available; until then the check fails closed for promotional).
- Compliance gate service: is_callable(contact, campaign, number, now) returning allowed or a
  list of reasons. Checks: consent valid for category, not suppressed, DND rule, calling window in
  contact timezone, number series allowed for category, org KYC + A2P declaration complete.
  Pure deterministic code, heavily unit-tested.
- Campaigns: CRUD with fields from §5E incl. call category; actions schedule/start/pause/resume/
  stop/duplicate. start validates, creates campaign_contacts + queued calls in one transaction,
  returns immediately.
- Dispatcher (Celery beat + task): selects due jobs with SELECT … FOR UPDATE SKIP LOCKED,
  re-runs compliance gate, enforces concurrency (org plan, campaign, provider account) and CPS
  via Redis counters with DB as source of truth, then hands off to telephony — in this phase use
  FakeProvider only.
- Retry policy: attempts, interval, which outcomes retry.
- Web: contact list, contact detail/timeline, import wizard, compliance settings page,
  campaign list, campaign wizard, campaign detail (static progress for now).

Tests: compliance gate matrix; duplicate start requests create no duplicate jobs; concurrency and
CPS limits respected under parallel workers; paused/stopped campaigns dispatch nothing.
```

---

## PHASE 5 — Telephony (Plivo)

```
PHASE 5 — TELEPHONY WITH PLIVO

Goal: real outbound calls to consenting test numbers with a correct, durable call state machine.

Build (apps/api/modules/telephony + calls, worker tasks):
- TelephonyProvider protocol per master prompt §5G. Implementations: PlivoProvider (real) and
  FakeProvider (tests/local only). Provider chosen per org/number via config.
- Verify current Plivo docs for: Make Call API params, answer/hangup/ring/recording callbacks,
  signature validation (V3), <Stream> XML attributes, extraHeaders, rate/CPS limits, India
  number rules. Record findings in docs/decisions/0002-plivo.md.
- Answer URL endpoint: verify signature, look up call by our call_id, return <Stream> XML with
  bidirectional audio to the voice-engine URL and a short-lived signed session token.
  (Until Phase 6, the voice-engine can play a fixed greeting and hang up.)
- Webhook endpoints: hangup, ring, recording, stream status. Verify signature, persist raw event in
  call_webhook_events, dedupe on (provider, event key), enqueue processing, return 200 fast.
- Call state machine module: allowed transitions, idempotent apply_transition(), every change
  written to call_events in the same transaction; out-of-order events handled by state ordering
  rules; terminal states final.
- Reconciliation task: finds calls stuck in initiating/ringing/in_progress beyond a timeout and
  polls Plivo for real status.
- Recording task: download recording from Plivo URL → S3 → recordings row; retry; mark partial
  failures.
- Cost capture: billed duration and Plivo cost fields where provided.

Tests: state machine transition table; duplicate and out-of-order webhook sequences; signature
rejection; reconciliation; worker crash mid-dial does not create a second call (idempotency key).
Manual test: call my test number; show call row, events, webhook rows, recording in S3.
```

---

## PHASE 6 — Production voice engine (Pipecat)

```
PHASE 6 — REAL-TIME VOICE ENGINE

Goal: turn the Phase 0.5 spike into a production Pipecat service.

Build (apps/voice-engine):
- WS /ws/plivo: read Plivo start event, validate signed session token, fetch cached agent version
  config from internal API, build pipeline:
  FastAPIWebsocketTransport(PlivoFrameSerializer, SileroVADAnalyzer) → STT → context aggregator →
  LLM (function calling) → TTS → transport.output, interruptions enabled.
- Provider factory: STT/LLM/TTS services created from agent config; vendors from
  docs/decisions/0001; fallback provider on errors/timeouts where possible.
- Tools (via internal api, tenant-scoped): retrieve_knowledge, book_slot (stub to follow-up task
  until a calendar integration exists — label clearly), send_information (creates follow-up task),
  transfer_to_human (verify Plivo transfer method first), record_opt_out (suppresses immediately),
  end_call.
- Opening: spoken AI-identity + recording disclosure from agent config.
- Conversation control: silence timeout → one re-prompt → polite end; max duration warning → end;
  end-call conditions; context trimming/summarisation for long calls.
- Error handling: provider failure → fallback phrase → retry/switch → safe hangup; never leave a
  call open with dead air.
- Persistence: transcript segments with timestamps and speaker, per-turn latency metrics, token/
  audio/character usage → posted to api in batches and at end of call.
- Graceful shutdown: on SIGTERM stop accepting new sessions, report draining in /ready, let live
  calls finish up to a limit.
- Browser test mode: Pipecat WebRTC or WebSocket transport for the agent test console so agents
  can be tested without a phone call.
- Logs: structured, call_id/org_id tagged, no raw PII or full transcripts in logs.

Tests: pipeline construction from config; tool calls tenant-scoped; silence and max-duration
behaviour; opt-out suppresses; graceful shutdown; recorded-audio conversation tests where feasible.
Report latency p50/p95 from real test calls vs target.
```

---

## PHASE 7 — Call intelligence

```
PHASE 7 — CALL INTELLIGENCE

Goal: every completed call gets reliable, explainable structured analysis.

Build:
- Tables: transcripts, transcript_segments (if not already), call_analytics,
  call_analytics_corrections, followup_tasks (initial).
- Celery task on call completion: load transcript, run analysis LLM (separate from conversation
  model, configurable per org) with a versioned prompt, require JSON matching a Pydantic schema
  (master prompt §5H fields), retry on schema failure, store model name, prompt version,
  confidence and evidence quotes with segment references.
- Deterministic outcomes where possible (no_answer, busy, failed from telephony — no LLM).
- Follow-up generation rules from next_action/outcome (code, not LLM).
- Human review: endpoints + UI to correct any field; corrections stored separately with user and
  timestamp; displayed value = latest correction else AI value, both visible.
- Evaluation: export corrected calls as a labelled dataset; script that re-runs analysis on it and
  reports per-field accuracy/confusion; results saved to docs/evals/.
- Cost: analysis token usage recorded to usage_records.

Tests: schema validation and retry; telephony-derived outcomes skip LLM; corrections never
overwrite AI originals; follow-up rules.
```

---

## PHASE 8 — Dashboard and analytics

```
PHASE 8 — DASHBOARD, CALL SCREENS AND ANALYTICS

Goal: the product screens managers use every day, all from real data.

Build:
- Call history: server-side search/filter/sort/pagination (date, campaign, agent, outcome,
  intent, sentiment, status).
- Call detail: contact, campaign, agent version, status timeline from call_events, recording
  player via short-lived signed S3 URL (permission-checked, access audited), timestamped
  transcript synced to playback, AI analysis with evidence and confidence, correction controls.
- Analytics API: aggregate queries (or materialised views refreshed by Celery) for every metric in
  master prompt §5I, plus latency p50/p95 and cost per call. Filters as above.
- Overview dashboard + Analytics page with charts (Recharts or similar), empty states,
  skeletons, error states.
- Live campaign view: Redis pub/sub → FastAPI WebSocket (authenticated, org-scoped) → React;
  shows queued/ringing/in-progress/completed counts and live call list.
- Follow-ups page: list, assign, status, due dates, callback scheduling (respects compliance gate).

Tests: analytics numbers match fixture data exactly; WebSocket rejects other orgs; recording URL
requires permission and expires.
```

---

## PHASE 9 — Usage, billing, first integration

```
PHASE 9 — USAGE METERING, BILLING FOUNDATION, FIRST INTEGRATION

Goal: measure and limit usage correctly, and push results out to one external system.

Build:
- usage_records from persisted events only: call minutes (provider billed), STT seconds, LLM
  tokens (conversation + analysis), TTS characters, provider costs. Daily aggregation task.
- Plans and subscriptions tables: plan limits (minutes/month, concurrent calls, agents, seats).
  Enforcement in dispatcher and API. Usage and cost page in web.
- Billing provider: design the interface; implement Razorpay only after confirming current API
  docs and my approval (subscriptions, webhooks with signature verification, invoices history).
- Outbound webhooks integration: org-configured endpoints, events (call.completed,
  call.analyzed, followup.created), HMAC signatures, retries with backoff, delivery log, replay.
- Then ONE CRM or Google Sheets integration (ask me which) behind the integrations interface,
  OAuth tokens encrypted at rest.

Tests: usage totals reconcile with call records; limits block dispatch; webhook signatures and
retries; no credentials ever returned to the frontend.
```

---

## LOCAL RELEASE GATE — prove it works fully on your machine (before any AWS)

```
LOCAL RELEASE GATE

Goal: prove the whole product works end to end locally before anything is deployed to AWS.
Do not create AWS resources.

Run and report, using only consenting test numbers:
1. Fresh setup: clone → cp .env.example .env → make up → make migrate → make seed-dev works on
   a clean machine following README only.
2. Full user journey: register → verify email (console) → create org → invite teammate →
   create agent → upload knowledge doc → publish version → import contacts with consent →
   create campaign → start → real calls via Plivo through the tunnel → live dashboard updates →
   recordings in MinIO → transcripts → AI analysis → follow-ups → analytics numbers correct.
3. Compliance gates: contacts with expired consent, opt-out, wrong number series, outside calling
   window are all blocked and show the reason. In-call "don't call me" suppresses immediately.
4. Reliability on local: kill the worker mid-campaign, restart Redis, send duplicate and
   out-of-order webhooks (replay script), restart voice-engine during a call → no lost or
   duplicate calls; stuck calls reconciled.
5. Quality: 20+ test conversations across English, Hindi, Telugu; latency p50/p95; analysis
   accuracy vs my corrections.
6. Full suite: make test lint typecheck all green; no TODO placeholders in production paths.

Output docs/local-release-report.md with results, open issues, and a go/no-go for Phase 10.
```

---

## PHASE 10 — Hardening and AWS deployment

```
PHASE 10 — HARDENING AND AWS DEPLOYMENT

Goal: a secure, observable staging environment in ap-south-1, ready for a production review.
Prerequisite: docs/local-release-report.md says GO. Moving to AWS must be configuration and IaC
only (endpoint URLs, secrets, public URLs) — no application code changes for the move.

Build:
- IaC (tool chosen in Phase 0) for: VPC (public/private subnets, one NAT in non-prod,
  S3 gateway endpoint), ALB + ACM HTTPS, ECS Fargate services (api, worker, beat, voice-engine),
  RDS Postgres (private, encrypted, backups), ElastiCache Redis (private, encrypted),
  S3 buckets (private, encrypted, lifecycle/retention), CloudFront + S3 for web,
  Secrets Manager, IAM task roles (least privilege), CloudWatch log groups + alarms.
- Voice-engine on ALB: WebSocket support, long idle timeout, long deregistration delay,
  autoscaling on active sessions; worker autoscaling on queue depth.
- CI/CD (GitHub Actions): build + push images to ECR, run Alembic migration as one-off ECS task,
  deploy to staging, smoke tests, manual approval gate for prod, rollback procedure.
- Observability: Sentry for all services, OpenTelemetry traces api ↔ worker ↔ voice-engine,
  dashboards for call volume, failures, latency p50/p95, queue depth, cost.
- Security review: OWASP checklist, dependency scan, secrets scan, tenant isolation re-test,
  rate limits, upload security, webhook auth, recording access.
- Load and failure tests: N concurrent test calls (start small), duplicate webhooks, worker kill
  mid-campaign, provider outage simulation, Redis restart, deploy during live calls.
- Runbooks in docs/runbooks/: deploy, rollback, incident, stuck calls, provider outage,
  data deletion request.
- Updated monthly cost estimate from real staging measurements.
- compliance.md: every item marked implemented / verified / needs legal review.

Do not provision production until I approve the staging review and cost estimate.
```

---

## PHASES 11–15 — New UI, parity features, tone & performance

The prompts for these phases are in `docs/PHASE_PROMPTS_UI_AND_PERFORMANCE.md` (same rules: Session starter first, one phase per session).

| Phase | Name | Needs |
|---|---|---|
| 11 | Benchmark audit + new UI shell (web-next on port 5174) | Local only |
| 12 | Feature parity (+ surpass) with the benchmark | Phase 11 approved; your approval for any paid vendor |
| 13 | Call tone and agent performance engine (backend) | Phase 12; tone switch OFF until the legal position is confirmed |
| 14 | Tone & performance screens + coaching | Phase 13 |
| 15 | Switch to the new UI and deploy app.vakta | Phase 10 pipeline + your approval |

---

## Prompt for any phase when something breaks

```
Something is broken in Phase <N>: <describe symptom, paste error/logs>.
Reproduce it first with a failing test. Find the root cause, explain it in 3 lines, fix it,
make the test pass, run the full test/lint/typecheck suite, and report the files changed.
Do not change unrelated code or skip tests.
```
