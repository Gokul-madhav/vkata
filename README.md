# vkata

India-first, multi-tenant AI calling platform: Plivo telephony, Pipecat voice agents, FastAPI, Celery and React. The spec is in [`docs/MASTER_PROMPT.md`](docs/MASTER_PROMPT.md), and the status is in [`docs/progress.md`](docs/progress.md).

## Quick start (local)

Requirements: Docker Desktop and `make` (Windows: `winget install ezwinports.make`). Python and Node run in containers.

```
make up          # build + start everything (runs database migrations first), wait until healthy
```

Open http://localhost:5174 and **create an account**. Locally, no email is really sent: the verification, password-reset and invitation emails are written to the api log, so run `make logs S=api` and open the link from the `DEV EMAIL` line. Use Chrome or Firefox (Safari needs `COOKIE_SECURE=false` in `.env`, see `.env.example`).

**AI agents** need these keys in `.env`: `ANTHROPIC_API_KEY` (the agent's brain), `SARVAM_API_KEY` (voice) and `OPENAI_API_KEY` (embeddings for uploaded documents and FAQs). Without the OpenAI key, documents end as *Failed* with that reason; add it, `make up`, then press *Retry processing*.

**Phone calls** use a fake provider by default (`TELEPHONY_PROVIDER=fake`): the result depends on the number's last digit (0–5 completed, 6 no answer, 7 busy, 8 failed, 9 rejected). A campaign starts only after *Settings → Compliance* is filled, and only calls contacts with valid consent. Promotional campaigns stay blocked until a DND lookup exists (`docs/decisions/0007-contacts-compliance-campaigns.md`).

**Real calls through Plivo:** follow `docs/runbooks/plivo-test-call.md` (Plivo credentials in `.env`, then `make tunnel`). On your own computer, campaigns dial only the numbers in `DIAL_ALLOWLIST`; test calls and Instant leads can also ring people who agreed to be called.

**Going live:** `docs/aws.md` and `docs/runbooks/`.

| What | URL |
|---|---|
| Web app | http://localhost:5174 (also on 5173) |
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
apps/web-next       the web app: React + Vite + TypeScript + Tailwind
apps/web            the old web app, kept as a backup (make web-legacy)
packages/shared-schemas   settings base, JSON logging, health contracts, Sentry setup
infra/docker        Dockerfiles, nginx, Postgres init
spikes/             Phase 0.5 throwaway voice benchmark (never imported by apps)
docs/               architecture, decisions (ADRs), runbooks
```
