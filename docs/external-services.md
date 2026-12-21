# External services, credentials, and env vars

Status: Phase 0 draft · 2026-11-25. "You" means the platform owner. Secrets live in `.env` locally (never committed) and in AWS Secrets Manager from Phase 10.

## Accounts

| Service | Purpose | Provided by | Needed from | Notes |
|---|---|---|---|---|
| **Plivo** (India data region) | Calls, audio streaming, numbers | You (KYC as an India-registered business: GST/CIN/Udyam) | **Phase 0.5** | The data region cannot be changed later. Trial/test numbers for the spike |
| Plivo India numbers | Caller ID | You via Plivo | 0.5 (one landline for service-type tests) / 4 | 140 needs DLT (5–10 business days); 160 is BFSI only |
| Tata DLT (PE / TM) | 140/160 headers + templates | You | Before promotional production | Not needed for the spike if a landline number + service-type test calls are used |
| **Sarvam AI** | STT + TTS candidate (Indic) | You | **0.5** | API key |
| **Deepgram** | STT candidate | You | **0.5** | API key |
| **ElevenLabs** or **Cartesia** | TTS candidate | You | **0.5** | Only if Telugu support is confirmed |
| LLM provider (realtime + analysis + embeddings) | Conversation, analysis, embeddings | You | **0.5** (realtime), 3 (embeddings), 7 (analysis) | Decision D4 in risks.md |
| Google Cloud (Chirp) | Fallback STT | You | 0.5 optional | Only if A and B fail on Telugu |
| **cloudflared** (Cloudflare account + domain) or ngrok | Public HTTPS/WSS to localhost | You | **0.5** | A named tunnel needs a domain on Cloudflare; a quick tunnel works without one (URL changes each run) |
| GitHub | Repo + Actions | You | 1 | |
| Sentry | Error tracking | You | 1 (optional, disabled without a DSN) | |
| Email provider (SES / Postmark / Resend) | Verification, invites | You | After 2 (console sender until then) | |
| Razorpay | Billing | You | 9 (after approval) | |
| CRM / Google Sheets | First integration | You | 9 | You choose which |
| **AWS** | Hosting ap-south-1 | You | **10 only** | No AWS calls before Phase 10 |

## Environment variables

| Variable | Service(s) | Phase | Description |
|---|---|---|---|
| `APP_ENV` | all | 1 | `local` · `test` · `staging` · `prod` |
| `LOG_LEVEL` | all | 1 | `INFO` default |
| `DATABASE_URL` | api, worker | 1 | `postgresql+asyncpg://app_user:…@postgres:5432/vkata` |
| `DATABASE_MIGRATOR_URL` | api (alembic) | 1 | Owner role for migrations |
| `DATABASE_SYSTEM_URL` | worker | 2 | `app_system` role (BYPASSRLS) for cross-tenant jobs |
| `REDIS_URL` | api, worker, voice-engine | 1 | `redis://redis:6379/0` |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | api, worker | 1 | Redis |
| `S3_ENDPOINT_URL` | api, worker | 1 | `http://minio:9000` locally; empty on AWS |
| `S3_PUBLIC_ENDPOINT_URL` | api | 1 | Address a browser uses to open recording links: `http://localhost:<MINIO_PORT>` locally (Docker sets this); empty on AWS. Staging and production refuse to start if it points at localhost |
| `S3_REGION` | api, worker | 1 | `ap-south-1` |
| `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY` | api, worker | 1 | MinIO creds locally; IAM task role on AWS (empty) |
| `S3_BUCKET_RECORDINGS` / `S3_BUCKET_UPLOADS` / `S3_BUCKET_REPORTS` | api, worker | 1 | |
| `PUBLIC_API_URL` | api, worker | 1 | Tunnel/ALB HTTPS URL used in Answer URL + callbacks |
| `PUBLIC_VOICE_WS_URL` | api | 1 | `wss://…/ws/plivo` placed in `<Stream>` |
| `WEB_ORIGIN` | api | 1 | CORS + cookie domain |
| `VITE_API_BASE_URL` | web | 1 | |
| `JWT_SECRET` / `JWT_ACCESS_TTL_S` / `JWT_REFRESH_TTL_S` | api | 2 | |
| `INTERNAL_SERVICE_SECRET` | api, voice-engine | 3 | Signs internal service JWTs |
| `VOICE_SESSION_SECRET` | api, voice-engine | 5 | Signs per-call session tokens |
| `ANSWER_URL_SIGNING_SECRET` | api, worker | 5 | HMAC for `call_id` query params |
| `FIELD_ENCRYPTION_KEY` | api, worker | 9 | Encrypts integration secrets |
| `PLIVO_AUTH_ID` / `PLIVO_AUTH_TOKEN` | api, worker, voice-engine | 0.5 / 5 | voice-engine needs them for serializer auto hang-up |
| `TELEPHONY_FAKE_ENABLED` | api, worker | 4 | `true` only in local/test |
| `SARVAM_API_KEY` | voice-engine | 0.5 | |
| `DEEPGRAM_API_KEY` | voice-engine | 0.5 | |
| `ELEVENLABS_API_KEY` / `CARTESIA_API_KEY` | voice-engine | 0.5 | Optional |
| `LLM_API_KEY` (+ provider-specific names) | voice-engine, worker, api | 0.5 / 3 / 7 | |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | api, worker | 3 | |
| `ANALYSIS_MODEL` / `ANALYSIS_PROMPT_VERSION` | worker | 7 | |
| `CONSENT_VALIDITY_DAYS_PROMOTIONAL` / `_SERVICE` | api, worker | 4 | Defaults 180 / 7 (pending legal) |
| `PLATFORM_CALLING_WINDOW` | api, worker | 4 | Default `09:00-21:00` |
| `VOICE_MAX_SESSIONS_PER_TASK` / `VOICE_DRAIN_TIMEOUT_S` | voice-engine | 6 | |
| `SENTRY_DSN` | all | 1 | Empty disables Sentry |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | all | 1/10 | Optional |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` / `RAZORPAY_WEBHOOK_SECRET` | api | 9 | |

### Spike-only (`spikes/plivo-pipecat/.env`)
`PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, `PLIVO_FROM_NUMBER`, `TEST_TO_NUMBER` (your own consenting number), `PUBLIC_HOST`, `AUDIO_FORMAT` (`mulaw8k` | `l16_16k`), `STT_PROVIDER`, `TTS_PROVIDER`, `LLM_PROVIDER`, `LANGUAGE`, and the vendor API keys.
