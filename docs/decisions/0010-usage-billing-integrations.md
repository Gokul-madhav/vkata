# ADR 0010: Usage metering, plan limits, billing interface, outbound webhooks, Google Sheets (Phase 9)

Status: accepted for Phase 9, 2026-12-02. Owner choices: Google Sheets as the first integration;
billing interface only (Razorpay later, after approval and API-doc check).

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | **Usage only from persisted events**: `calls` (provider-billed seconds, talk time as fallback; provider cost) and `usage_records` (STT, LLM, TTS, analysis tokens). `usage_daily` is **rebuilt** for a day range (delete + insert), never incremented. | Totals always reconcile with the records (tested exactly); late provider callbacks are picked up by the next rebuild; re-running is safe. |
| 2 | Days are **UTC** in `usage_daily`; a call counts on the day it **ended**. | One unambiguous day key across orgs; usage_records already used UTC dates. |
| 3 | **Limits read live data**: minutes used = sum over `calls` ended in the subscription period (not the daily table). | A limit is never late by up to 10 minutes of aggregation. Calls in flight can overshoot by at most their own length. |
| 4 | When minutes run out or the subscription is cancelled, the dispatcher **skips the campaign** (calls stay queued) and test calls get 402. Agents and seats (members + pending invitations) are checked on create/invite. Concurrency = min(plan, `ORG_DEFAULT_MAX_CONCURRENT` or the org override). | Nothing is failed or lost because of billing; a plan upgrade simply resumes work. |
| 5 | **Plans are a global, read-only table** seeded by the migration; one **subscription per org** with a monthly period that rolls forward. A missing subscription gets Trial limits. | Simple, operator-controlled; safe default. |
| 6 | **Billing provider interface** (`change_plan`, `invoices`, `verify_webhook`) with a `manual` provider; owners can switch plans only while it is self-serve (dev/pilot). | Razorpay drops in later without touching limits or UI. Nothing is charged today. |
| 7 | **Outbox pattern** for events: delivery rows are written in the same transaction as the change; a global `delivery_queue` (ids only) is claimed with `SKIP LOCKED` and a lease. | No event without its change, no change without its event; parallel workers never double-send. |
| 8 | Stored payload = **ids only**; the body is built at send time. | No personal data in the delivery log; erased contacts are never sent later. Trade-off: a replay shows current data. |
| 9 | **Signatures**: `X-Vkata-Signature: v1=HMAC-SHA256(secret, "{ts}.{body}")`, timestamp header, event id stable across retries/replays. Retries 1 m, 5 m, 30 m, 2 h, 6 h (6 tries). | Industry-standard verification and replay protection; receivers can de-duplicate. |
| 10 | **SSRF guard**: https with a public host at save time; every resolved address re-checked at send; no redirects; `WEBHOOK_ALLOW_PRIVATE_URLS` only for local development (refused in staging/production). | An org admin must not be able to make vkata call into its private network. |
| 11 | **Secrets at rest with Fernet** (`ENCRYPTION_KEYS`, MultiFernet for rotation; dev key derived from `JWT_SECRET`, refused in staging/production). Webhook secrets shown once; OAuth tokens never returned. | Database leaks don't leak credentials; the frontend never holds them. |
| 12 | **Google Sheets**: OAuth code flow + PKCE + single-use Redis state (10 min), scope `drive.file` (only files vkata creates), a new spreadsheet with a header, `valueInputOption=RAW`, phone masked by default, revoke on disconnect. Delivered through the same outbox/retry/log as webhooks. | Least privilege; no formula injection; one delivery pipeline. |
| 13 | Integrations and webhooks are **admin+**; usage page **viewer+**; plan change **owner**. All changes audited. | They export the org's data or change what it pays. |

## Not decided / later

- Razorpay: subscriptions, signature-verified webhooks, invoice history (after approval and checking current docs).
- Prices for STT/LLM/TTS (only telephony cost is real today).
- Plan prices and limits are placeholders.
- More connectors (HubSpot, Zoho, Salesforce, WhatsApp) behind the same `integrations` model.
