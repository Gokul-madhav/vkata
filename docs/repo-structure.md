# Repository structure

Status: Phase 0 draft · 2026-11-25 · updated in Phase 1 (2026-11-29, ADR 0004): worker and voice-engine packages are named `worker/` and `voice_engine/`, not `app/`, so the three apps can share one uv workspace. This is the monorepo layout from master prompt §9, refined. Folders are created in the phase that first needs them.

```
/
├── apps/
│   ├── api/                              # FastAPI modular monolith
│   │   ├── pyproject.toml
│   │   ├── alembic.ini · migrations/     # Alembic env + versions
│   │   └── app/
│   │       ├── main.py                   # app factory, routers, middleware
│   │       ├── core/                     # settings, logging, security (JWT, hashing), errors
│   │       ├── database/                 # async engine, session, Base, mixins, RLS session hook
│   │       ├── middleware/               # request ID, org context, rate limit, error envelope
│   │       ├── common/                   # pagination, storage client (S3/MinIO), clock, ids
│   │       ├── modules/
│   │       │   ├── auth/                 # register/login/refresh/verify/reset
│   │       │   ├── organizations/        # orgs, settings, retention
│   │       │   ├── members/              # memberships, roles, invitations
│   │       │   ├── agents/               # drafts, versions, prompt assembly
│   │       │   ├── knowledge/            # documents, chunks, retrieval
│   │       │   ├── contacts/             # contacts, tags, imports, timeline
│   │       │   ├── compliance/           # profile, consent, suppression, DND adapter, numbers, gate
│   │       │   ├── campaigns/            # CRUD, lifecycle, job creation
│   │       │   ├── calls/                # calls, state machine, events, transcripts, analysis
│   │       │   ├── telephony/            # TelephonyProvider, plivo/, fake/, webhooks, answer URL
│   │       │   ├── analytics/            # aggregate queries
│   │       │   ├── followups/            # tasks, rules, callbacks
│   │       │   ├── integrations/         # outbound webhooks, CRM adapters
│   │       │   ├── billing/              # plans, subscriptions, usage, limits
│   │       │   ├── audit/                # audit log service
│   │       │   └── internal/             # voice-engine service endpoints
│   │       └── tests/                    # cross-module tests (tenant isolation, RLS)
│   ├── voice-engine/                     # Pipecat real-time service
│   │   └── voice_engine/
│   │       ├── main.py                   # FastAPI: /health, /ready, /ws/plivo, /ws/browser-test
│   │       ├── sessions/                 # session registry, draining, token validation
│   │       ├── pipeline/                 # pipeline builder from session config
│   │       ├── providers/{stt,llm,tts}/  # provider interfaces + factories wrapping Pipecat services
│   │       ├── telephony/plivo/          # start-event parsing, serializer config
│   │       ├── tools/                    # LLM tool defs → internal API calls
│   │       ├── context/                  # context window trimming / summarisation
│   │       ├── metrics/                  # per-turn latency observer, usage counters
│   │       ├── api_client/               # typed client for /internal/v1
│   │       └── tests/
│   ├── worker/                           # Celery workers + beat
│   │   └── worker/
│   │       ├── celery_app.py             # app, queues, routing, beat schedule
│   │       ├── tasks/                    # dispatch, dial, reconcile, recording, analysis, import, docs, usage, webhooks, retention
│   │       ├── schedulers/               # beat schedule definitions
│   │       └── tests/
│   └── web/                              # React + Vite + TS + Tailwind
│       └── src/
│           ├── app/                      # providers, router, layout shell, theme
│           ├── pages/                    # route-level pages
│           ├── features/                 # feature folders (agents, campaigns, calls, …)
│           ├── components/ui/            # design-system primitives
│           ├── lib/                      # utils, formatters, auth store
│           ├── hooks/                    # shared hooks
│           ├── api/                      # generated OpenAPI client + query hooks
│           └── styles/                   # tokens, Tailwind base
├── packages/
│   └── shared-schemas/                   # Python pkg: enums, state table, event + internal API contracts
├── spikes/
│   └── plivo-pipecat/                    # Phase 0.5 throwaway benchmark (not imported by apps)
├── infra/
│   ├── docker/                           # Dockerfiles, compose overrides, minio init, postgres init (roles, extensions)
│   └── aws/                              # Terraform (Phase 10): modules/, envs/{dev,staging,prod}
├── scripts/                              # dev helpers: seed, webhook replay, tunnel
├── docs/
│   ├── MASTER_PROMPT.md · PHASE_PROMPTS.md
│   ├── architecture.md · data-model.md · call-lifecycle.md · api-contract.md
│   ├── repo-structure.md · frontend-map.md · voice-engine.md · telephony.md
│   ├── compliance.md · aws.md · external-services.md · risks.md · progress.md
│   ├── decisions/                        # ADRs + verification logs (0000…)
│   ├── runbooks/                         # local tunnel, deploy, incidents, stuck calls…
│   └── evals/                            # analysis accuracy reports (Phase 7)
├── .github/workflows/                    # ci.yml (lint, typecheck, test), later deploy.yml
├── docker-compose.yml
├── .env.example
├── Makefile
└── pyproject.toml                        # uv workspace root (members: apps/*, packages/*)
```

## Python tooling (decided in Phase 1: uv workspaces, ADR 0004)

**uv workspaces**: one lockfile for api, voice-engine, worker, and shared-schemas, with fast installs in CI and Docker. Each app keeps its own `pyproject.toml` so images install only their own dependencies. Pipecat's heavy dependencies (torch for Silero VAD, if not using ONNX) then stay out of the api and worker images.

## Rules

- `apps/*` never import each other. Shared code goes in `packages/shared-schemas` (contracts only, no business logic).
- The worker **does** import api service modules (same monolith codebase, deployed as a separate process). It is packaged by installing `apps/api` as a dependency of `apps/worker`. This avoids duplicating business logic, and the boundary is the process, not the code. Alternative: a single `backend` package with two entrypoints. Decided in Phase 1: uv workspace with `vkata-api` as a dependency of `vkata-worker` (ADR 0004).
- `spikes/` is never imported by `apps/`.
