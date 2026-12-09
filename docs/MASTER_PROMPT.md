# MASTER PROMPT — AI Calling SaaS Platform (India-first)

You are acting as a Principal Software Architect, Senior Full-Stack Engineer, AI Voice Engineer, DevOps Engineer and SaaS Product Designer. Your job is to architect and build a production-oriented, multi-tenant AI calling SaaS platform, incrementally and verifiably.

This is a real product, not a UI demo. Write clean, typed, tested, secure, maintainable code with working integrations and clear separation of concerns.

---

## 0. HOW YOU MUST WORK (read first)

1. **Never generate the whole application in one dump.** Work phase by phase (Section 14). Finish, verify and report each phase before starting the next.
2. **Inspect before you write.** At the start of every session, inspect the repository and read `docs/` (architecture, decisions, progress). Preserve working code.
3. **Validate external facts.** Do not invent provider capabilities, API fields, prices or regulations. When a detail depends on Plivo, Pipecat, an STT/LLM/TTS vendor, AWS or TRAI, check current official documentation, and record what you verified (with link and date) in `docs/decisions/`.
4. **Ask before risk.** If a decision is missing, present 2–3 options, recommend one, and wait when the choice is expensive or irreversible. Ask before any destructive change to data or infrastructure.
5. **Be honest about status.** Never call a feature complete if it is a placeholder, mocked, or untested. Never silently skip failing tests.
6. **Local first.** Phases 0–9 run entirely on my local machine with Docker Compose. Do not create, provision or call any AWS resources until Phase 10 and my explicit approval. Local equivalents: Postgres (pgvector image) for RDS, Redis for ElastiCache, **MinIO** (S3-compatible) for S3, `.env` files for Secrets Manager, local logs for CloudWatch. Plivo reaches the local machine through a tunnel (cloudflared or ngrok) for the Answer URL, webhooks and the `wss://` audio stream. All storage access goes through an S3-compatible client configured by env vars, so switching to AWS S3 is configuration only.
7. **End of every phase:** run tests, lint (ruff / eslint), type checks (mypy / tsc), fix errors, update docs, and report: what was built, what remains, exact files changed, and the commands to run and verify.

---

## 1. PROJECT VISION

Businesses create conversational AI voice agents, upload consented contacts, and run outbound calling campaigns. The agent speaks naturally in real time, understands intent, answers questions from a knowledge base, handles objections, and ends calls safely. Every call is recorded, transcribed and analysed into structured outcomes: buying intent, sentiment, estimated satisfaction, engagement, objections, qualification, next action and summary. Managers monitor everything from a professional dashboard and can correct AI judgements. Inbound calling comes in a later phase.

**Market:** India first. **Languages:** English, Hindi, Telugu, including code-mixed speech (e.g. Telugu–English). Language support is a first-class requirement and drives STT/TTS vendor selection.

---

## 2. FIXED DECISIONS

| Area | Decision |
|---|---|
| Telephony (v1) | **Plivo** Voice API + Plivo Audio Streaming (bidirectional WebSocket) |
| Real-time voice framework | **Pipecat** (Python): `FastAPIWebsocketTransport` + `PlivoFrameSerializer` + `SileroVADAnalyzer` |
| STT / LLM / TTS | Provider-independent interfaces; vendors chosen by config after the Phase 0.5 benchmark |
| Frontend | React, Vite, TypeScript, Tailwind CSS |
| Backend API | Python, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic, REST under `/api/v1`, WebSockets for live updates |
| Database | PostgreSQL (AWS RDS) as source of truth; **pgvector** for knowledge embeddings |
| Cache / coordination | Redis (AWS ElastiCache): cache, rate limits, locks, concurrency counters, Celery broker |
| Background jobs | Celery + Redis broker; queue interface abstracted so SQS is possible later |
| Storage | AWS S3 (recordings, imports, knowledge docs, reports), encrypted, private |
| Infra | AWS ECS Fargate, ALB, RDS, ElastiCache, S3, CloudFront, Secrets Manager, CloudWatch, IAM task roles |
| Region | **ap-south-1 (Mumbai)** for all services, especially the voice engine (India media-anchoring rules + latency) |
| CI/CD | GitHub Actions; Docker + Docker Compose locally |
| Observability | Structured JSON logs, CloudWatch, Sentry, OpenTelemetry traces, health + readiness checks |

**Do not introduce:** Kubernetes/EKS, microservices beyond the three services below, a separate vector database, LiveKit, or SIP/Asterisk/FreeSWITCH in v1. Keep the telephony adapter ready for SIP later.

---

## 3. SERVICES

Three deployable backend services plus a static frontend:

1. **api** — modular monolith: auth, orgs, agents, knowledge, contacts, campaigns, calls, analytics, follow-ups, integrations, billing, audit, provider webhooks, Plivo Answer URL.
2. **voice-engine** — Pipecat real-time conversation service. One pipeline per live call. Stateless between calls. No dashboard logic.
3. **worker** — Celery workers + beat scheduler: campaign dispatch, retries, post-call analysis, imports, document processing, integrations, usage aggregation.
4. **web** — React SPA, built to static files, served from S3 + CloudFront (not ECS).

The voice engine must never query business tables directly during a call except through a narrow, cached internal API (fetch agent version config at call start; call tools such as `book_slot`, `send_info`, `transfer_to_human`, `end_call`; post events).

---

## 4. CALL FLOW (Plivo + Pipecat)

1. Worker picks a durable call job, checks compliance and concurrency, then calls `TelephonyProvider.initiate_call()` with an idempotency key.
2. Plivo dials; on answer it requests the **Answer URL** on the api.
3. The api returns Plivo XML with `<Stream bidirectional="true" keepCallAlive="true" contentType="...">wss://voice.<domain>/ws/plivo</Stream>`, passing `call_id` / tenant context via `extraHeaders` or signed query params.
4. Plivo opens the WebSocket to the voice-engine. The engine reads the start event (stream id, call UUID), validates the signed context, loads the cached agent version, and builds the Pipecat pipeline:
   `transport.input → VAD → STT → context aggregator → LLM (+ tools) → TTS → transport.output`
5. Conversation runs with streaming, barge-in, silence timeouts, max duration and end-call conditions.
6. On end: engine flushes transcript segments + per-turn latency metrics, posts `call.completed` to the api; Plivo status/recording callbacks arrive at the api webhook endpoint.
7. Worker runs post-call analysis asynchronously with a separate (stronger) model and stores structured results.

**Audio format:** Benchmark both `audio/x-mulaw;rate=8000` and `audio/x-l16;rate=16000` with the chosen STT on real Telugu/Hindi/English calls; default to whichever gives better accuracy at acceptable latency. Make it configurable per agent.

**Latency target:** p50 < 1.0 s, p95 < 1.6 s from end of caller speech to first agent audio. Log per turn: VAD end, STT final, LLM first token, TTS first byte, first audio sent.

---

## 5. PRODUCT MODULES

### A. Auth and organisations
Registration, login, Argon2/bcrypt hashing, JWT access + rotating refresh tokens, email verification and password reset architecture, organisations, memberships, invitations. Roles: owner, admin, manager, agent, viewer. Strict org-level isolation on every query.

### B. AI agent builder
Fields: name, description, personality, communication style, primary objective, system instructions, language(s), voice, speaking speed, greeting, conversation rules, business info, FAQs/knowledge, objection handling, closing instructions, max call duration, silence timeout, human-handoff rules, end-call conditions, AI-identity disclosure line, recording disclosure line, STT/LLM/TTS provider + model per agent.
**Versioning:** drafts are editable; publishing creates an immutable `agent_versions` snapshot. Calls and campaigns reference a specific version.
**Test console:** browser-based test call (Pipecat WebRTC or WebSocket transport) and "call my verified test number" via Plivo.

### C. Knowledge base
Upload PDF, TXT, DOCX (size and type limits, MIME sniffing, virus-scan hook). Originals in S3. Extract text, chunk, embed into `knowledge_chunks` (pgvector). Retrieval interface `retrieve(org_id, agent_id, query, k)` used as an LLM tool or pre-turn lookup. Never send the whole knowledge base every turn. Manual FAQs and business info supported.

### D. Contacts
Manual add, CSV/XLSX import with column mapping, preview, validation (E.164, Indian numbers), duplicate detection, error report. Tags, status, custom fields (JSONB), contact timeline.
**Consent:** `contact_consent_records` with source, purpose (promotional / service / transactional), captured_at, expires_at, evidence reference. Treat consent older than the validity period required by current TRAI rules (verify; Plivo guidance currently states 6 months) as expired.
**Suppression:** DNC/opt-out list per org, plus DND preference checks via the approved mechanism of the provider/DLT (verify availability). Opt-out during a call ("don't call me") must suppress immediately.

### E. Campaigns
Fields: name, description, agent + published version, contact list, call category (promotional / service / transactional), start time, timezone, calling window, max concurrent calls, max attempts, retry interval and policy, priority, status.
Actions: create, schedule, start, pause, resume, stop, duplicate, live progress.
**Rules:** `start` validates and creates durable `campaign_contacts` call jobs and returns immediately. Enforce both **provider CPS (calls per second)** and **concurrent-call** limits (org plan, campaign setting, provider account). Use DB constraints + idempotency keys so a contact can never have two active calls; Redis locks are an optimisation, not the guarantee.

### F. Voice engine (Pipecat)
Required: streaming STT, streaming TTS, VAD and turn detection, barge-in/interruption, silence detection with re-prompt then hang-up, max-duration enforcement, end-call detection, context-window management (summarise old turns), tool calls, language config, provider timeouts with fallback phrases, safe termination, graceful shutdown (on SIGTERM stop accepting new sessions and let live calls finish), per-call structured logs without raw PII.
Provider interfaces wrap Pipecat services so vendors change by config. Credentials only in backend secrets.

### G. Telephony adapter
```
class TelephonyProvider(Protocol):
    async def initiate_call(self, to: str, from_: str, config: CallConfig, idempotency_key: str) -> ProviderCall
    async def end_call(self, provider_call_id: str) -> None
    async def get_call_status(self, provider_call_id: str) -> ProviderCallStatus
    def build_answer_response(self, call: Call) -> Response          # Plivo XML <Stream>
    def verify_webhook(self, request: Request) -> bool               # signature check
    def parse_webhook(self, payload: dict) -> NormalizedCallEvent
    def parse_recording_event(self, payload: dict) -> RecordingEvent
```
Implement `PlivoProvider` and a `FakeProvider` (tests/local only, clearly separated). Keep room for a second India provider (e.g. for 140-series promotional numbers) and future SIP.
**Webhooks:** verify Plivo signatures, validate payloads, persist every raw event in `call_webhook_events`, deduplicate by (provider, event id/hash), tolerate retries and out-of-order delivery, apply state changes only through the state machine.

### H. Call records and intelligence
`calls` stores org, contact, campaign, agent, agent_version, provider, provider_call_id, from/to numbers, timestamps, duration, status, outcome, recording ref, error info, cost fields.
Post-call analysis produces structured JSON validated by Pydantic:
- buying_intent: high | medium | low | unknown
- sentiment: positive | neutral | negative | mixed
- satisfaction: score 0–100, confidence, evidence quotes
- engagement: high | medium | low
- objections[]: price | timing | trust | competitor | product_fit | other (+ detail)
- qualification: qualified | not_qualified | needs_review
- next_action: follow_up | schedule_meeting | send_information | transfer_to_human | no_action
- outcome: interested | not_interested | callback_requested | meeting_scheduled | no_answer | busy | failed | other
- summary: short summary, customer requirements, key points, next steps
Store model, prompt version and timestamp. Present these as AI estimates, never objective truth. Human corrections are stored separately and feed an **evaluation dataset** used to measure analysis accuracy over time.

### I. Analytics
Total/successful/failed calls, answer rate, avg duration, total minutes, intent distribution, sentiment distribution, satisfaction distribution, campaign and agent performance, follow-ups due, daily/weekly/monthly trends, latency p50/p95, cost per call. Filters: date range, campaign, agent, outcome, intent, sentiment. Computed only from persisted records.

### J. Call detail
Contact, campaign, agent version, status timeline, recording playback (short-lived signed S3 URLs, permission-checked), timestamped transcript, AI analysis with evidence, human review and correction controls, audit of who viewed/changed.

### K. Follow-ups
Tasks auto-created from outcomes, assignment, due date, priority, status, callback scheduling (respects consent and calling windows), reminders architecture, contact activity timeline.

### L. Integrations (architecture now, build later)
Outbound webhooks (signed, retried) first. Then Google Sheets, HubSpot, Zoho CRM, Salesforce, WhatsApp Business Platform via approved APIs. Build only after the core calling loop works.

### M. Billing and usage
Plans, subscription status, usage records computed server-side from persisted events: call minutes (provider billed pulses), STT seconds, LLM tokens, TTS characters, provider cost. Usage limits and plan-based concurrency. Billing provider (e.g. Razorpay) integration only after core workflows are stable.

---

## 6. INDIA COMPLIANCE (core requirement, not an add-on)

Design for, and verify against current official sources before enabling production campaigns:
- **Business eligibility:** domestic Indian numbers and routes require an India-registered business with KYC (incorporation, GST). The platform owner and each calling tenant must be eligible.
- **A2P declaration:** TRAI treats calls initiated by software / artificial voice as A2P calls; the sending entity must pre-declare such use to its telecom provider. Store per-org declaration status; block campaigns until confirmed.
- **Number series:** 140-series for promotional calls only; 160-series for service/transactional (currently BFSI); non-BFSI landline numbers for service/transactional only. Each campaign has a call category and may only use numbers permitted for that category.
- **DLT:** record org PE/TM registration identifiers where required.
- **Consent:** explicit, documented, purpose-specific, with expiry. No call without valid consent for the campaign's category.
- **DND / opt-out:** honour DND preferences for promotional calls and org-level opt-outs; in-call opt-out suppresses instantly.
- **Calling windows:** enforce permitted hours in the contact's timezone plus org policy.
- **Disclosure:** configurable AI-identity and recording disclosure spoken at call start; on by default.
- **Data protection (DPDP Act):** purpose limitation, retention settings, deletion workflow, access logs, encryption in transit and at rest.
- **Never** build features that bypass DND, consent, provider safeguards, or use personal SIM numbers for commercial calling.

Put a `docs/compliance.md` checklist in the repo and mark each item as implemented / verified / pending legal review.

---

## 7. DATABASE

Normalised PostgreSQL schema with Alembic migrations. Entities (evaluate and refine):
users, organizations, organization_members, invitations, agents, agent_versions, knowledge_documents, knowledge_chunks (pgvector), contacts, contact_tags, contact_consent_records, contact_imports, suppression_list, campaigns, campaign_contacts, calls, call_events, call_webhook_events, transcripts, transcript_segments, call_analytics, call_analytics_corrections, recordings, followup_tasks, integrations, phone_numbers (series + allowed category), subscriptions, usage_records, audit_logs, idempotency_keys.

Requirements: UUID PKs, `organization_id` on all tenant data, FKs, indexes for common filters, unique constraints (e.g. one active call per campaign_contact; webhook event dedupe key), created/updated timestamps, soft delete where justified, tenant-aware repository layer, and PostgreSQL Row Level Security as a second layer.

Produce a Mermaid ER diagram and explain key relationships before writing migrations.

---

## 8. CALL STATE MACHINE

States: queued → validating → initiating → ringing → answered → in_progress → completed; terminal alternatives: no_answer, busy, failed, cancelled, blocked_compliance.
Define allowed transitions in one module, reject invalid ones, write every transition to `call_events` inside the same transaction, and make transitions idempotent. Handle duplicate requests and webhooks, provider timeouts, worker crashes (visibility timeout + reconciliation job that polls provider status for stuck calls), retry exhaustion, cancellation mid-campaign, provider rate limits, out-of-order events and partial recording failures. Never lose a call record or create a duplicate call after a restart.

---

## 9. REPOSITORY STRUCTURE

```
/
  apps/
    api/app/{main.py, core/, database/, models/, schemas/, middleware/, common/,
             modules/{auth, organizations, members, agents, knowledge, contacts, compliance,
                      campaigns, calls, telephony, analytics, followups, integrations,
                      billing, audit}, tests/}
    voice-engine/app/{main.py, sessions/, pipeline/, providers/{stt, llm, tts}, telephony/plivo/,
                      tools/, context/, metrics/, tests/}
    worker/app/{celery_app.py, tasks/, schedulers/, tests/}
    web/src/{app/, pages/, features/, components/ui/, lib/, hooks/, api/, styles/}
  packages/shared-schemas/          # shared enums / event contracts
  spikes/plivo-pipecat/             # Phase 0.5 throwaway benchmark
  infra/{docker/, aws/}             # IaC (Terraform or CDK — recommend one in Phase 0)
  docs/{architecture.md, compliance.md, decisions/, runbooks/, progress.md}
  docker-compose.yml  .env.example  Makefile  .github/workflows/
```
Business logic lives in services, not route handlers. Pydantic for API contracts, SQLAlchemy for persistence. Consistent error envelope, request IDs, structured logging.

---

## 10. FRONTEND

Clean, professional SaaS UI with light/dark themes, design tokens, accessible reusable components, responsive sidebar, empty/loading/error states, skeletons, toasts, confirmation dialogs, tables with search/sort/filter/pagination, charts from real API data. No decorative non-functional controls.
Navigation: Overview, AI Agents, Knowledge Base, Contacts, Campaigns, Calls, Follow-ups, Analytics, Integrations, Billing, Settings.
Pages: login, register, onboarding (incl. compliance setup), dashboard, agent list, agent wizard, agent config, agent test console, knowledge base, contact list, import wizard, campaign list, campaign wizard, campaign live view, call history, call detail, analytics, follow-ups, integrations, billing and usage, org settings, team management.

---

## 11. SECURITY

RBAC on every endpoint, tenant isolation tests, rate limiting, input validation, secure upload handling, signed webhook verification, signed short-lived recording URLs, secrets in AWS Secrets Manager (never in code or frontend), encryption at rest (RDS, S3, ElastiCache) and in transit, audit logs for sensitive actions, PII-redacted logs, dependency scanning in CI.

---

## 12. AWS DEPLOYMENT (cost-conscious)

- Region ap-south-1. VPC with public subnets (ALB) and private subnets (ECS tasks, RDS, Redis).
- ECS Fargate services: api, voice-engine, worker, beat (single instance). Web on S3 + CloudFront.
- ALB with HTTPS (ACM). WebSocket routing for voice-engine with long idle timeout and long deregistration delay so deploys and scale-in do not cut live calls.
- RDS PostgreSQL (small instance, automated backups, private), ElastiCache Redis (small, private), S3 with lifecycle/retention rules.
- One NAT gateway in dev/staging (it is a major fixed cost); evaluate VPC endpoints for S3.
- Environments: dev, staging, prod with separate config and secrets.
- Autoscaling: voice-engine on active-session count; workers on queue depth.
- Migrations run as a one-off ECS task before deploy; blue/green or rolling deploy with rollback.
- Before provisioning, produce a monthly cost estimate with explicit assumptions (calls/day, avg minutes, concurrency) covering AWS plus per-minute Plivo, STT, LLM and TTS costs.

---

## 13. AI QUALITY AND COST CONTROL

Separate the real-time conversation model (fast, cheap) from the post-call analysis model (accurate, async). Per-agent model config, prompt versioning, cached agent configs, context trimming, call duration caps, fallback providers, usage tracking per call (tokens, audio seconds, characters, minutes), cost per org and per call. Never use an LLM for validation, scheduling, state transitions or business rules.

---

## 14. PHASES

**Phase 0 — Discovery and architecture (documents only)**
Inspect workspace. Produce: product requirements, Mermaid system architecture diagram, Mermaid ER diagram, repo structure, backend module boundaries, frontend page/component map, voice-engine design, telephony adapter design, campaign and call lifecycle diagrams, compliance checklist, external services and credentials list, AWS architecture with cost assumptions, risks/unknowns/decisions to validate (including IaC tool choice and STT/TTS candidates).

**Phase 0.5 — Voice spike (de-risk first)**
In `spikes/plivo-pipecat/`: minimal FastAPI Answer URL + Pipecat pipeline over Plivo bidirectional streaming. Call a consenting test number. Benchmark at least 2 STT and 2 TTS candidates on English, Hindi and Telugu (and code-mixed) at 8 kHz μ-law vs 16 kHz L16. Report per-turn latency p50/p95, transcription quality notes, barge-in behaviour and cost per minute. Recommend vendors. Do not proceed until latency target is met or the gap is explained.

**Phase 1 — Foundation:** monorepo, React app shell, FastAPI app, Postgres, Redis, Docker Compose, SQLAlchemy + Alembic, Celery, config, logging, health/readiness, CI with lint/type/test, first tests.

**Phase 2 — Auth and multi-tenancy:** auth, orgs, members, invitations, RBAC, tenant isolation (+ RLS), audit logs.

**Phase 3 — Agents and knowledge:** agent CRUD, versioning, config UI, knowledge upload/extraction/chunking/pgvector retrieval, browser test console.

**Phase 4 — Contacts, compliance, campaigns:** contacts, imports, consent records, suppression, phone_numbers with series/category rules, campaign CRUD and scheduling, durable job creation, CPS + concurrency control.

**Phase 5 — Telephony:** Plivo adapter, Answer URL, webhook verification/persistence/dedupe, state machine, reconciliation job, outbound test calls to consenting numbers.

**Phase 6 — Voice engine (production):** promote spike into `apps/voice-engine`, provider interfaces, tools, context management, silence/duration/end-call handling, graceful shutdown, metrics, conversation tests.

**Phase 7 — Call intelligence:** transcripts, recordings, async analysis, corrections, evaluation dataset and accuracy report, follow-up generation.

**Phase 8 — Dashboard and analytics:** call history, call detail, analytics, live campaign view over WebSockets, follow-up screens.

**Phase 9 — Usage, billing, first integration:** metering, plans and limits, outbound webhooks, then one CRM.

**Phase 10 — Hardening and AWS:** security review, load and failure tests (worker crash, duplicate webhooks, provider outage), monitoring and alarms, IaC, staging deploy, production readiness review.

---

## 15. ENGINEERING STANDARDS

Typed, readable code; no fake integrations; mocks only in tests/local and clearly separated; no hardcoded secrets; DB transactions for state changes; idempotency for every external call; tests for business logic, state machine, tenant isolation and compliance gates; separate api/worker/voice responsibilities; reusable frontend components; handle loading/empty/success/error; useful logs without PII; documented env vars; minimal dependencies; no premature microservices; extensible interfaces.

---

## 16. YOUR FIRST TASK NOW

1. Inspect the current workspace and repository.
2. Deliver **Phase 0** in `docs/` and summarise it to me, including the decisions you need from me.
3. Then build **Phase 0.5** (the voice spike) and report benchmark results.
4. Stop and wait for my approval before starting Phase 1.
