## 12. Folder map: where everything lives

```
vkata/
├── apps/
│   ├── api/                 FastAPI main brain
│   │   ├── app/
│   │   │   ├── main.py          app start, routers
│   │   │   ├── api/             v1 router, internal API, health
│   │   │   ├── modules/         auth, agents, knowledge, contacts, compliance,
│   │   │   │                    campaigns, calls, telephony, conversations, …
│   │   │   ├── common/          email, storage, llm, embeddings, rate limit …
│   │   │   ├── core/            settings, security, errors
│   │   │   ├── database/        models, session, tenant (RLS)
│   │   │   └── tests/           pytest tests
│   │   └── migrations/          Alembic database migrations
│   ├── worker/              Celery worker + beat (tasks/, schedulers/)
│   ├── voice-engine/        Pipecat live voice service
│   ├── web-next/            the website: src/components/kit, src/i18n, src/pages
│   └── web/                 the old website (retired, kept as a backup)
├── packages/shared-schemas/ shared settings, logging, health, Sentry
├── infra/docker/            Dockerfiles, nginx config, Postgres init
├── infra/prod/              the live server's compose file, HTTPS (Caddy), settings example
├── infra/terraform/         creates the AWS server, storage, backups and alarms
├── scripts/prod/            deploy, rollback, backup (every 6 hours), restore, smoke test
├── scripts/                 tunnel.py (ngrok), seed_demo_agent.py, …
├── spikes/                  Phase 0.5 throwaway voice benchmark (not used by apps)
├── docs/                    architecture, decisions (ADRs), runbooks, progress
├── docker-compose.yml       the whole local stack
├── Makefile                 short commands (make up, make test…)
├── pyproject.toml, uv.lock  Python workspace (uv)
├── .env.example             every setting explained
├── .github/workflows/       ci.yml (checks), deploy.yml (deploy, with your approval)
└── WORKFLOW.md              ← this file
```

---

## 13. How to run, test and develop

Only **Docker Desktop** and **make** are needed (Python and Node run inside containers).

**Easiest way (Windows): double-click `start-vakta.bat`** in the project folder. It starts Docker Desktop if needed, builds and starts every service, asks (15 s, default No) whether to start the ngrok tunnel for real phone calls, and opens the web app. With the tunnel, it writes the new `PUBLIC_API_URL` / `PUBLIC_VOICE_WS_URL` into `.env` and restarts the services for you (`scripts/tunnel.py --write-env`); keep the tunnel window open during calls. Put your free fixed ngrok domain in `.env` as `NGROK_API_DOMAIN` and the api address stays the same every time (`docs/runbooks/local-tunnel.md`); the tunnel window also restarts ngrok by itself if it stops. **`stop-vakta.bat`** stops everything and the tunnel; your data is kept.

```
make up          # build + start everything, wait until healthy
make down        # stop (data is kept)
make logs S=api  # follow one service's logs (api, worker, voice-engine, web…)
make test        # pytest + vitest
make lint        # ruff + eslint
make typecheck   # mypy --strict + tsc
make check       # lint + typecheck + test (same as CI)
make fmt         # auto-format
make migrate     # apply database migrations
make tunnel      # public URLs so Plivo can reach your laptop
make web-next-build  # rebuild + restart the website on :5174
make web-next-dev    # website with hot reload on :5175
make web-legacy      # start the old website (backup only) on :5176
```

| Open | URL |
|---|---|
| Website | http://localhost:5174 (5173 opens the same site, so old links work) |
| API docs | http://localhost:8000/api/v1/docs |
| API health | http://localhost:8000/health |
| Voice-engine health | http://localhost:8001/health |
| MinIO console | http://localhost:9001 |

**Development workflow:**
1. Change code → `make up` (rebuilds) → try it in the browser.
2. A database change = a new Alembic migration in `apps/api/migrations/versions/`.
3. `make check` must pass before committing.
4. Important decisions get an ADR in `docs/decisions/`; phase results go in `docs/progress.md`; **this file gets updated too**.
5. **CI** (`.github/workflows/ci.yml`) runs on every pull request and every push to `master`: Python lint/typecheck/tests with real Postgres + Redis, lint/typecheck/tests/build for both websites (`web` and `web-next`), dependency audits, and Docker image builds.
