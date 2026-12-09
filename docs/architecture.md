# Architecture

Status: Phase 0 draft · 2026-11-25 · Source of truth for requirements: [`MASTER_PROMPT.md`](MASTER_PROMPT.md)

## 1. Product overview

This is a multi-tenant, India-first SaaS for **outbound AI voice campaigns**:

1. A business signs up, completes KYC and compliance setup, and builds an **AI agent**: persona, goal, languages, voice, knowledge, and guardrails.
2. It publishes an **immutable agent version**, imports **consented contacts**, and launches a **campaign** with a call category, calling window, and concurrency.
3. The platform dials through **Plivo**. Each answered call is bridged over a bidirectional WebSocket to a **Pipecat** pipeline (VAD → STT → LLM + tools → TTS) that talks with the person in English, Hindi, Telugu, or code-mixed speech.
4. Each call is recorded, transcribed, and **analysed asynchronously** into structured outcomes (intent, sentiment, objections, next action, …). Managers review the results, correct them, and act on follow-ups.

Inbound calling, CRM integrations, and billing come later (Phases 9+).

### Personas

| Persona | Role(s) | Main jobs |
|---|---|---|
| Business owner | owner | Sign up, KYC/compliance, billing, team |
| Ops / campaign manager | admin, manager | Agents, contacts, campaigns, monitoring, corrections |
| Sales / support rep | agent | Follow-ups, call review |
| Stakeholder | viewer | Dashboards (read-only) |
| Platform operator (us) | internal | Tenant support, provider accounts, compliance oversight |

### Non-functional requirements

| NFR | Target |
|---|---|
| Conversational latency (end of caller speech → first agent audio) | p50 < 1.0 s, p95 < 1.6 s |
| Call record durability | No lost or duplicate calls across restarts (DB constraints + idempotency) |
| Tenant isolation | App-layer filters **and** Postgres RLS |
| Availability (v1) | Single region (ap-south-1), multi-AZ for data stores in prod |
| Compliance | Every dial passes a deterministic compliance gate; fail closed |
| Privacy | DPDP-aligned retention and deletion; no raw PII in logs |

## 2. Services and boundaries

| Service | Runtime | Owns | Must NOT |
|---|---|---|---|
| **api** | FastAPI (modular monolith) | All business data and rules; REST `/api/v1`; WebSockets for live UI; Plivo Answer URL and webhooks; internal API for voice-engine | Run long jobs inline; hold call audio |
| **voice-engine** | FastAPI + Pipecat | One pipeline per live call; real-time STT/LLM/TTS; in-call tools via internal API; per-turn metrics | Query business tables; make business decisions (compliance, scheduling, state transitions) |
| **worker** | Celery workers + one beat | Campaign dispatch, retries, reconciliation, post-call analysis, recording download, imports, document processing, usage aggregation, outbound webhooks | Serve HTTP; talk to the frontend |
| **web** | React SPA (static) | UI only | Hold secrets; compute metrics (all metrics come from the API) |

Shared contracts (enums, event payloads, internal API schemas) live in `packages/shared-schemas` and are consumed by all three Python services. TS types for the web app are generated from the api's OpenAPI.

### Communication

| From → To | Mechanism | Notes |
|---|---|---|
| web → api | HTTPS REST, WSS (live updates) | JWT access token; refresh via httpOnly cookie |
| api → worker | Celery tasks over Redis | Enqueue after DB commit (transactional outbox pattern for critical tasks) |
| worker → Plivo | HTTPS REST (Make Call, Get Call) | Idempotency key per call attempt |
| Plivo → api | HTTPS (Answer URL, status, recording callbacks) | V3 signature verified |
| Plivo ↔ voice-engine | WSS bidirectional audio | Signed session token in `extraHeaders` |
| voice-engine → api | HTTPS internal API (service token) | Agent config (cached), tools, transcript and metric batches, `call.completed` |
| voice-engine → STT/LLM/TTS | Vendor WebSocket / HTTPS streaming | Provider interfaces, selected per agent |
| api → web (live) | Redis pub/sub → FastAPI WS | Org-scoped channels |

## 3. System diagram

```mermaid
flowchart LR
  subgraph Client
    U[Browser - React SPA]
  end

  subgraph AWS["AWS ap-south-1 (local: Docker Compose)"]
    CF[CloudFront + S3<br/>static web]
    ALB[ALB HTTPS / WSS]
    API[api<br/>FastAPI modular monolith]
    VE[voice-engine<br/>FastAPI + Pipecat]
    WK[worker<br/>Celery]
    BEAT[beat<br/>Celery scheduler]
    PG[(Postgres + pgvector<br/>RDS)]
    RD[(Redis<br/>ElastiCache)]
    S3[(S3 / MinIO<br/>recordings, imports, docs)]
    SM[Secrets Manager / .env]
  end

  subgraph Vendors
    PL[Plivo Voice API<br/>+ Audio Streaming]
    STT[STT vendor]
    LLM[LLM vendor<br/>realtime + analysis]
    TTS[TTS vendor]
  end

  PSTN((Callee phone))

  U --> CF
  U -- REST / WSS --> ALB
  ALB --> API
  ALB -- wss /ws/plivo --> VE
  API --> PG
  API --> RD
  API --> S3
  WK --> PG
  WK --> RD
  WK --> S3
  BEAT --> RD
  API -- enqueue --> RD
  RD -- tasks --> WK
  WK -- Make Call --> PL
  PL -- Answer URL / callbacks --> ALB
  PL <-- bidirectional audio --> VE
  PL <--> PSTN
  VE -- internal API --> API
  VE <--> STT
  VE <--> LLM
  VE <--> TTS
  WK -- analysis --> LLM
  WK -- embeddings --> LLM
  SM -.-> API & VE & WK
```

## 4. Backend module boundaries (api)

Each module under `apps/api/app/modules/<name>/` has `router.py` (thin), `service.py` (business logic), `repository.py` (tenant-scoped data access), `schemas.py` (Pydantic), `models.py` (SQLAlchemy), and `tests/`. A module calls another module **only through its service interface**, never through its repository or models.

| Module | Responsibility | Depends on |
|---|---|---|
| auth | Register, login, JWT/refresh, verification, reset | organizations, audit |
| organizations | Org CRUD, org settings, retention policy | audit |
| members | Memberships, roles, invitations | organizations, audit |
| agents | Agent drafts, publishing immutable versions, prompt assembly | knowledge, audit |
| knowledge | Documents, chunking, embeddings, `retrieve()` | storage, worker tasks |
| contacts | Contacts, tags, imports, timeline | compliance |
| compliance | Org compliance profile, consent, suppression, DND adapter, phone_numbers, **compliance gate** | — (pure + repositories) |
| campaigns | Campaign CRUD, lifecycle actions, job creation | agents, contacts, compliance |
| calls | Call records, **state machine**, call events, transcripts, recordings, analysis results, corrections | — |
| telephony | `TelephonyProvider` (Plivo, Fake), Answer URL, webhooks | calls |
| analytics | Aggregates and trends | calls (read models) |
| followups | Tasks from outcomes, callbacks | calls, compliance |
| integrations | Outbound webhooks, CRM adapters | calls, followups |
| billing | Plans, subscriptions, usage, limits | — |
| audit | Append-only audit log | — |
| internal | Service-token endpoints for voice-engine | agents, knowledge, calls, compliance, followups |

## 5. Cross-cutting concerns

- **Config**: pydantic-settings, env vars only. Secrets come from `.env` locally and Secrets Manager on AWS (injected as env by ECS).
- **Errors**: one envelope `{ "error": { "code", "message", "details", "request_id" } }`.
- **Request IDs**: `X-Request-ID` is accepted or generated, propagated to Celery headers and the voice-engine, and included in every log line.
- **Logging**: structured JSON, with a PII redaction filter (phone numbers masked to the last 4 digits, no transcript text).
- **Tracing**: OpenTelemetry (api ↔ worker ↔ voice-engine). Sentry is enabled only when a DSN is set.
- **Storage**: one S3-compatible client (boto3, `endpoint_url` from env). MinIO locally, S3 on AWS.
- **Time**: everything is stored in UTC. Calling windows are evaluated in the contact's timezone (default `Asia/Kolkata`).

## 6. Local-first topology (Phases 0–9)

`docker compose up` runs: postgres (pgvector image), redis, minio (+ bucket init), api, worker, beat, voice-engine, web (Vite dev server). A **cloudflared** tunnel (recommended over ngrok: free stable named tunnels and WebSocket support) exposes `PUBLIC_API_URL` (Answer URL, webhooks) and `PUBLIC_VOICE_WS_URL` (`wss://…/ws/plivo`). Moving to AWS changes configuration only. See [aws.md](aws.md).

## 7. Related documents

[data-model.md](data-model.md) · [call-lifecycle.md](call-lifecycle.md) · [api-contract.md](api-contract.md) · [repo-structure.md](repo-structure.md) · [frontend-map.md](frontend-map.md) · [voice-engine.md](voice-engine.md) · [telephony.md](telephony.md) · [compliance.md](compliance.md) · [aws.md](aws.md) · [external-services.md](external-services.md) · [risks.md](risks.md) · [progress.md](progress.md)
