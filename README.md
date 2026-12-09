# vkata

India-first, multi-tenant AI calling platform: Plivo telephony, Pipecat voice agents, FastAPI, Celery and React. The spec is in [`docs/MASTER_PROMPT.md`](docs/MASTER_PROMPT.md), and the status is in [`docs/progress.md`](docs/progress.md).

## Quick start (local)

Requirements: Docker Desktop and `make` (Windows: `winget install ezwinports.make`). Python and Node run in containers.

```
make up          # build + start everything (runs database migrations first), wait until healthy
```

Open http://localhost:5173 and **create an account**. Locally, no email is really sent: the verification, password-reset and invitation emails are written to the api log, so run `make logs S=api` and open the link from the `DEV EMAIL` line. Use Chrome or Firefox (Safari needs `COOKIE_SECURE=false` in `.env`, see `.env.example`).

**AI agents and knowledge** (Phase 3) need two keys in `.env`: `ANTHROPIC_API_KEY` (test console) and `OPENAI_API_KEY` (embeddings for uploaded documents and FAQs). Without the OpenAI key, documents end as *Failed* with that reason; add it, `make up`, then press *Retry processing*.

**Contacts and campaigns** (Phase 4) never dial a real phone yet: calls go to a fake provider whose result depends on the number's last digit (0–5 completed, 6 no answer, 7 busy, 8 failed, 9 rejected). A campaign only starts after *Settings → Compliance* is filled (KYC approved, A2P declared, DLT entity ID, a 1601/1600/140 number with an approved header), and only calls contacts with valid consent for its call type. Promotional campaigns cannot call at all until a DND lookup exists (`docs/decisions/0007-contacts-compliance-campaigns.md`).

**Real calls through Plivo** (Phase 5) are off by default (`TELEPHONY_PROVIDER=fake`). To call your own phone, follow `docs/runbooks/plivo-test-call.md`: Plivo credentials and `DIAL_ALLOWLIST` in `.env`, `make tunnel`, then `POST /api/v1/calls/test`. Locally a real provider dials **only** numbers in `DIAL_ALLOWLIST`. Until Phase 6 the call speaks the disclosures, plays a chime and hangs up. Call history, webhooks and recordings: `GET /api/v1/calls/{id}` (ADR 0002).

| What | URL |
|---|---|
| Web app | http://localhost:5173 |
| API docs (OpenAPI) | http://localhost:8000/api/v1/docs |
| API health / readiness | http://localhost:8000/health · /ready |
| Voice-engine health | http://localhost:8001/health · /ready |
| MinIO console | http://localhost:9001 (user `vkata`, password from `.env.example`) |

```
make test        # pytest (real Postgres + Redis) + vitest
make lint        # ruff + eslint
make typecheck   # mypy --strict + tsc
make fmt         # auto-format
make logs S=api  # follow one service's logs
make migrate     # apply migrations by hand (make up already does)
make tunnel      # public HTTPS/WSS URLs for Plivo (docs/runbooks/local-tunnel.md)
make down        # stop (data volumes are kept)
```

Configuration: copy `.env.example` to `.env` to override anything. Every variable is documented there.

## Layout

```
apps/api            FastAPI modular monolith (app/)
apps/worker         Celery worker + beat (worker/)
apps/voice-engine   Pipecat real-time service (voice_engine/)
apps/web            React + Vite + TypeScript + Tailwind
packages/shared-schemas   settings base, JSON logging, health contracts, Sentry setup
infra/docker        Dockerfiles, nginx, Postgres init
spikes/             Phase 0.5 throwaway voice benchmark (never imported by apps)
docs/               architecture, decisions (ADRs), runbooks
```
