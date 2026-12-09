# ADR 0004: Phase 1 foundation tooling

Status: **Accepted** · 2026-11-29 · you approved proceeding with the Phase 0 recommendations ("I am granting all the permission and do it").

## Decisions

| # | Decision | Why | Alternatives |
|---|---|---|---|
| 1 | **uv workspaces** (risk D9): one `uv.lock` at the root; members `apps/api`, `apps/worker`, `apps/voice-engine`, `packages/shared-schemas` | One lockfile, fast installs; each image installs only its own package (`uv sync --package`), so Pipecat/torch stay out of api and worker images | poetry (slower, weaker workspace support) |
| 2 | **Package names**: api keeps `app`; worker is `worker`, voice-engine is `voice_engine` (not `app/` in each, as `repo-structure.md` drafted) | Three top-level `app` packages collide in one workspace venv, in mypy and in pytest | Separate venvs per app (loses the single lock and shared tooling) |
| 3 | **Worker depends on `vkata-api`** (repo-structure.md open question) | Business logic lives once in the api; the worker is a separate process running the same code | Single `backend` package with two entrypoints |
| 4 | **All tooling runs in Docker** (`make` → `docker compose run tools/web-tools`) | Windows Smart App Control blocked native wheels in Phase 0.5 (R15); identical results to CI | Native Python/Node on Windows |
| 5 | **Local object storage: `cgr.dev/chainguard/minio:latest`** instead of `minio/minio` | MinIO stopped publishing free images on Docker Hub/Quay in Oct 2025 (pulls fail: "repository does not exist" / 401). Chainguard's free rebuild is current (RELEASE.2026-11-23) and includes `mc`. Production remains AWS S3 (master prompt §2 unchanged) | RustFS, SeaweedFS (S3-compatible, not MinIO); community MinIO mirrors (unverified provenance) |
| 6 | **Tunnel: ngrok** (risk D7) via `make tunnel` | Already installed and configured on this machine; cloudflared's stable URL needs a domain you don't have yet (D11) | cloudflared named tunnel once a domain exists |
| 7 | **Sentry SDK 3.x** through one helper (`shared_schemas.observability.init_sentry`) with explicit `data_collection` (no user info, bodies, SQL params, queue payloads, frame variables) | 3.x removed `send_default_pii` and the `[fastapi]`/`[celery]` extras; restrictive settings keep phone numbers and transcripts out of Sentry | — |
| 8 | **Web**: React 19.3, React Router 7.18 (not 8), Vite 8, Tailwind 4.3, TypeScript 6.0 (not 7) | `typescript-eslint` 8.74 supports TypeScript `<6.1`; React Router 7 is the version whose API is known and tested here | TS 7 / Router 8 once the ecosystem catches up |
| 9 | **Migration 0001 creates `pgcrypto` and `vector` extensions** (otherwise empty) | Extensions must reach RDS through migrations, not a Docker init script | Init script (local only, would drift from AWS) |
| 10 | The web status page calls **only the api**; `/api/v1/system/status` checks the voice-engine over the private network | The voice-engine keeps no public HTTP surface or CORS | Browser calls both services |

## Verified (2026-11-29)

- Image pulls: `minio/minio`, `minio/mc` (Docker Hub) → "pull access denied, repository does not exist"; `quay.io/minio/minio` → 401. `cgr.dev/chainguard/minio:latest` → works, `minio version RELEASE.2026-11-23T00-10-37Z`. Background: [MinIO Docker image changes (Minimus)](https://www.minimus.io/post/minio-docker-image-changes-how-to-find-a-secure-minio-alternative), [GIGAZINE, 2025-10-23](https://www.gigazine.net/gsc_news/en/20251023-minio-stops-distributing-free-docker-images), [Chainguard free MinIO containers](https://www.chainguard.dev/de-DE/unchained/secure-and-free-minio-chainguard-containers).
- npm registry: `typescript-eslint@8.74.0` peer `typescript >=4.8.4 <6.1.0`; `@vitejs/plugin-react@6.3.0` peer `vite ^8`.
- Sentry SDK 3.0.1 source: `ClientConstructor` has `data_collection: DataCollectionUserOptions`, no `send_default_pii`; uv warned the `fastapi`/`celery` extras no longer exist.
- Resolved versions are in `uv.lock` and `apps/web/package-lock.json` (e.g. FastAPI 0.165, SQLAlchemy 2.1.9, Celery 5.7, Pipecat 1.17.0, Alembic 1.20).

## Risks accepted

- Chainguard's free tier serves only `:latest`, so the local MinIO version floats. It is dev-only; pin by digest if a change ever breaks tests.
- The free ngrok plan's limit on simultaneous endpoints is **UNVERIFIED**; `make tunnel` starts two (api and voice). If refused, use a paid plan or run one tunnel at a time.
