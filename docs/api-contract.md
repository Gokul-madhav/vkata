# API contract

Status: Phase 0 draft · 2026-11-25 · auth/orgs/members/audit **built in Phase 2** (2026-11-29, ADR 0005); compliance, contacts, imports, campaigns **built in Phase 4** (2026-11-30, ADR 0007); calls (read, test call), Plivo provider endpoints and `/internal/v1/voice-sessions` **built in Phase 5** (2026-11-30, ADR 0002); live schema at `/api/v1/docs`. All public endpoints are under `/api/v1` and return JSON. Schema names refer to Pydantic models in `apps/api/app/modules/<module>/schemas.py`.

## Conventions

- **Auth.** `Authorization: Bearer <access JWT>` (about 15 min). The refresh token is in an httpOnly, Secure, SameSite=Strict cookie scoped to `/api/v1/auth`.
- **Org context.** The active org comes from the `X-Org-Id` header **and is validated against the caller's membership**. The server never trusts the header alone.
- **Roles** (cumulative): `viewer < agent < manager < admin < owner`. "≥ manager" means manager, admin, or owner.
- **Pagination.** `?limit=&cursor=` returns `{ items, next_cursor }`. Sort uses `?sort=field,-field`.
- **Errors.** `{ error: { code, message, details?, request_id } }`. Cross-tenant access returns **404**, never 403, so resource existence does not leak.
- **Email links** carry their one-time token in the URL fragment (`/verify-email#token=…`, `/reset-password#token=…`, `/invite#token=…`), so it never reaches server logs. The web page POSTs it.
- **Idempotency.** `Idempotency-Key` header is accepted on `POST` for campaign actions, imports, and test calls.

## Public endpoints

### auth (no org context)
| Method | Path | Role | Request → Response |
|---|---|---|---|
| POST | /auth/register | public | RegisterRequest → AuthTokens (+ creates org) |
| POST | /auth/login | public (rate-limited) | LoginRequest → AuthTokens |
| POST | /auth/refresh | cookie | — → AuthTokens (rotates the refresh token, detects reuse) |
| POST | /auth/logout | authed | — → 204 (revokes the token family) |
| POST | /auth/verify-email | public | VerifyEmailRequest → 204 |
| POST | /auth/resend-verification | authed | — → 204 |
| POST | /auth/forgot-password | public (rate-limited) | ForgotPasswordRequest → 204 (always) |
| POST | /auth/reset-password | public | ResetPasswordRequest → 204 |
| GET | /auth/me | authed | — → MeResponse (user + memberships) |

### organizations / members
| Method | Path | Role | Request → Response |
|---|---|---|---|
| POST | /orgs | authed | OrgCreate → OrgOut |
| GET | /orgs/current | viewer | — → OrgOut |
| PATCH | /orgs/current | admin | OrgUpdate → OrgOut |
| GET | /orgs/current/members | viewer | — → Page[MemberOut] |
| PATCH | /orgs/current/members/{id} | admin | MemberRoleUpdate → MemberOut |
| DELETE | /orgs/current/members/{id} | admin | — → 204 |
| POST | /orgs/current/invitations | admin | InvitationCreate → InvitationOut |
| GET | /orgs/current/invitations | admin | — → Page[InvitationOut] |
| DELETE | /orgs/current/invitations/{id} | admin | — → 204 (revoke) |
| POST | /invitations/preview | public (token holder) | InvitationToken → InvitationPreview (org name, role, status) |
| POST | /invitations/accept | authed (email must match) | InvitationToken → MemberOut |

### compliance
| Method | Path | Role | Request → Response |
|---|---|---|---|
As built in Phase 4 (ADR 0007):

| Method | Path | Role | Request → Response |
|---|---|---|---|
| GET | /compliance/profile | viewer | — → ProfileOut |
| PUT | /compliance/profile | admin | ProfileUpdate → ProfileOut (audited with a diff) |
| GET | /compliance/reference | viewer | — → content categories, series → categories, reason messages, platform window, consent validity |
| GET | /phone-numbers | viewer | — → NumberOut[] (with `allowed_categories`) |
| POST | /phone-numbers | admin | NumberCreate → NumberOut · 422 `number_series_not_allowed` (mobiles), 409 `phone_number_exists` |
| PATCH | /phone-numbers/{id} | admin | NumberUpdate → NumberOut |
| GET | /suppressions | viewer | q → Page[SuppressionOut] |
| POST | /suppressions | manager | SuppressionCreate → OptOutResult (revokes consents, cancels queued calls) |
| DELETE | /suppressions/{id} | admin (audited) | — → 204 · 409 for `erasure`/`complaint` entries |

The gate dry run is `GET /campaigns/{id}/preflight` (no separate `/compliance/check`).

### agents
> **Built in Phase 3:** all rows below except `test/browser-session` and `test/phone-call` (Phase 5/6). Also built: `GET /agents/catalog` (replaces `/catalog/voice-providers`), `GET /agents/{id}/prompt` (manager: rendered draft prompt), `POST /agents/{id}/versions/{vid}/restore` (manager: copy a version into the draft). `PATCH` takes `expected_revision` (409 `draft_conflict`); publish returns 422 `agent_incomplete` with the problems, 409 `no_changes`. Delete is not yet blocked by campaigns (none exist until Phase 4).

| Method | Path | Role | Request → Response |
|---|---|---|---|
| GET | /agents | viewer | — → Page[AgentSummary] |
| POST | /agents | manager | AgentCreate → AgentOut |
| GET | /agents/{id} | viewer | — → AgentOut (draft + current version) |
| PATCH | /agents/{id} | manager | AgentDraftUpdate → AgentOut |
| DELETE | /agents/{id} | admin | — → 204 (soft delete; blocked if a campaign is active) |
| POST | /agents/{id}/publish | manager | PublishRequest → AgentVersionOut |
| GET | /agents/{id}/versions | viewer | — → Page[AgentVersionSummary] |
| GET | /agents/{id}/versions/{vid} | viewer | — → AgentVersionOut |
| POST | /agents/{id}/test/chat | manager | TestChatRequest → TestChatResponse (+ retrieved chunks) |
| POST | /agents/{id}/test/browser-session | manager | — → BrowserTestSession (voice-engine WS URL + token) |
| POST | /agents/{id}/test/phone-call | manager | TestCallRequest (verified test number) → CallOut |
| GET | /catalog/voice-providers | viewer | — → ProviderCatalog (allowed STT/LLM/TTS + voices + languages) |

### knowledge
> **Built in Phase 3:** all rows below, plus `GET /agents/{id}/knowledge/{doc_id}` and `POST /agents/{id}/knowledge/{doc_id}/reprocess` (manager; 409 while processing <15 min). Upload errors: 413 `file_too_large`, 415 `unsupported_file`, 422 `empty_file` / `file_rejected`, 409 `duplicate_document`, 503 `storage_unavailable`.

| Method | Path | Role | Request → Response |
|---|---|---|---|
| GET | /agents/{id}/knowledge | viewer | — → Page[KnowledgeDocOut] |
| POST | /agents/{id}/knowledge/uploads | manager | multipart file → KnowledgeDocOut (status=uploaded) |
| POST | /agents/{id}/knowledge/faqs | manager | FaqCreate → KnowledgeDocOut |
| DELETE | /agents/{id}/knowledge/{doc_id} | manager | — → 204 |
| POST | /agents/{id}/knowledge/search | manager | KnowledgeSearchRequest → KnowledgeSearchResult |

### contacts
| Method | Path | Role | Request → Response |
|---|---|---|---|
| GET | /contacts | viewer | q, tag, status, consent (purpose with a valid consent), cursor → Page[ContactSummary] |
| GET | /contacts/tags | viewer | — → TagCount[] |
| POST | /contacts | manager | ContactCreate (phone normalised to +91 E.164) → ContactOut · 409 `contact_exists` (details.contact_id) |
| GET/PATCH/DELETE | /contacts/{id} | viewer / manager / manager | ContactUpdate → ContactOut · DELETE is soft |
| GET | /contacts/{id}/timeline | viewer | — → TimelineItem[] (audit, calls, call events) |
| POST | /contacts/{id}/consents | manager | ConsentCreate → ConsentOut (201) |
| POST | /contacts/{id}/consents/{cid}/revoke | manager | {reason} → ConsentOut |
| POST | /contacts/{id}/opt-out | manager | {note} → OptOutResult |
| POST | /contacts/{id}/erase | admin (audited) | — → 204 (synchronous DPDP erasure) |
| POST | /contact-imports | manager | multipart CSV/XLSX (≤10 MB) → UploadOut (columns, suggested mapping, sample) · 415 / 413 / 422 |
| GET | /contact-imports, /contact-imports/{id} | viewer | — → Page[ImportOut], ImportOut |
| POST | /contact-imports/{id}/preview | manager | {mapping, on_duplicate} → {counts, rows} (nothing written) |
| POST | /contact-imports/{id}/confirm | manager | ImportOptions (mapping, on_duplicate, tags, consent) → 202 ImportOut · same options again = same result, different = 409 |
| GET | /contact-imports/{id}/errors.csv | manager | — → text/csv |

### campaigns
| Method | Path | Role | Request → Response |
|---|---|---|---|
| GET | /campaigns | viewer | — → Page[CampaignSummary] |
| POST | /campaigns | manager | CampaignCreate → CampaignOut |
| GET/PATCH/DELETE | /campaigns/{id} | viewer / manager / manager | CampaignUpdate (full in draft; live: name, description, priority, max_concurrent) → CampaignOut (with `progress`) · 422 `agent_not_published` |
| GET | /campaigns/{id}/preflight | viewer | — → Preflight (ready, campaign reasons, callable now, blocked counts by reason, effective window) |
| POST | /campaigns/{id}/start · /schedule | manager | `Idempotency-Key` header; schedule takes {start_at} → 202 LaunchResult {campaign, jobs_created} · 422 `campaign_not_ready` (details.reasons) / `audience_empty` · 409 `campaign_already_launched` |
| POST | /campaigns/{id}/pause · /resume · /stop · /duplicate | manager | stop takes {reason} → CampaignOut (duplicate → new draft) |

Per-campaign contact lists (`/campaigns/{id}/contacts`) are deferred to Phase 8; progress counts are on CampaignOut.

### calls
| Method | Path | Role | Request → Response |
|---|---|---|---|
| GET | /calls | viewer | `campaign_id`, `status`, `limit≤200` → CallSummary[] (number masked) **(built, Phase 5)** |
| GET | /calls/views | viewer | same filters and `q` as `/calls` → CallViews: how many calls in each quick view (`live`, `interested`, `unanswered`, `incoming`, `problems`), answered, talk seconds. `/calls` takes `view=` **(built)** |
| GET | /calls/{id} | viewer | — → CallDetail: state history, provider webhooks (raw payload for manager+ only), recordings, billing **(built, Phase 5)** |
| GET | /calls/{id}/recordings/{rid}/url | manager (audited) | — → `{url, expires_in_s: 300}` presigned **(built, Phase 5)** |
| POST | /calls/test | manager | `{agent_id, to, phone_number_id?, consent_confirmed?}` → 202 CallSummary. `to` is a saved test number, in `DIAL_ALLOWLIST`, or any Indian number with `consent_confirmed: true` (else 422 `not_a_test_number`; limit `RATE_TEST_CALL_ORG`, default 30 an hour per org, 429); gate reasons → 422 `call_not_allowed` with `details.reasons`; 429 `capacity_reached` **(built, Phase 5)** |
| GET | /calls/{id}/transcript | viewer | — → TranscriptOut |
| GET | /calls/{id}/analysis | viewer | — → CallAnalysisOut (AI + corrections + effective) |
| POST | /calls/{id}/analysis/corrections | manager | CorrectionCreate → CorrectionOut |

### analytics / followups / integrations / billing / audit
| Method | Path | Role | Request → Response |
|---|---|---|---|
| GET | /analytics/overview · /trends · /campaigns · /agents · /latency · /costs | viewer | AnalyticsFilters → *Report |
| GET/POST | /followups | agent / manager | FollowupCreate → FollowupOut |
| PATCH | /followups/{id} | agent | FollowupUpdate → FollowupOut |
| POST | /followups/{id}/schedule-callback | agent | CallbackRequest → FollowupOut (gate-checked) |
| GET/POST/PATCH/DELETE | /integrations/webhooks[/{id}] | admin | WebhookEndpointIn → WebhookEndpointOut (secret shown once) |
| GET | /integrations/webhooks/{id}/deliveries | admin | — → Page[DeliveryOut] |
| POST | /integrations/webhooks/{id}/deliveries/{did}/replay | admin | — → DeliveryOut |
| GET | /integrations | admin | — → IntegrationOut[] (Sheets, Calendar, WhatsApp, Slack, HubSpot) |
| POST | /integrations/{kind}/connect | admin | Google: client_id, client_secret (empty = the saved ones) → authorize_url; others: the pasted key → IntegrationOut |
| PATCH/DELETE | /integrations/{kind} | admin | events, include_phone (Sheets, Slack) / disconnect |
| GET · PUT · POST | /integrations/whatsapp/templates · /messages · /test | admin | approved templates · which messages are on · test to the team number |
| GET | /billing/details | viewer | — → where this period's credits went |
| GET | /billing/payments | admin | page → credits and add-ons bought |
| POST | /billing/plan/order | admin | {code} → Razorpay order for one month of a plan; then `/billing/credits/verify` |
| PUT | /admin/orgs/{id}/agent-limit | platform admin | {max_agents or null} → the business's own agent limit (null = the plan's) |
| GET | /billing/subscription · /usage | owner, admin | — → SubscriptionOut / UsageReport |
| GET | /audit-logs | admin | filters → Page[AuditLogOut] |

### ops
| GET | /health | public | liveness |
|---|---|---|---|
| GET | /ready | public | DB + Redis check (+ draining flag on voice-engine) |
| GET | /health/all | public | everything works? 200 `{"status":"ok"}` or 503 `{"status":"error"}`: also worker + beat (heartbeat in Redis) and the voice engine. No details; for an outside monitor |

## Provider endpoints (Plivo → api)

**Built in Phase 5 (ADR 0002).** Every URL carries our signed query `?o=<org hex>&c=<call hex>&s=<hmac>`; without it → 403, only logged. Plivo's `X-Plivo-Signature-V3` is verified (port of the SDK algorithm) over `PUBLIC_API_URL` + path + query and the form params; invalid → stored with `signature_valid=false`, 403, never processed.

| Method | Path | Purpose |
|---|---|---|
| POST | /api/v1/telephony/plivo/answer | Inline: `answered` + `<Speak>` disclosures + `<Stream bidirectional keepCallAlive extraHeaders="t=…">`, or `<Hangup/>` if the call is not live |
| POST | /api/v1/telephony/plivo/ring | Ring callback |
| POST | /api/v1/telephony/plivo/hangup | Hangup callback (cause, duration, billed duration, cost) |
| POST | /api/v1/telephony/plivo/recording | Record API callback (`recording_id`, `record_url`, …) |
| POST | /api/v1/telephony/plivo/stream | Stream status callback (`Event` started/stopped/failed) |

Each callback: persist raw into `call_webhook_events` (unique provider + dedupe key) → enqueue `telephony.process_webhook` → return 200 (a duplicate is acknowledged with 200 and not re-enqueued).

## Internal endpoints (voice-engine → api)

> **Built in Phase 3 (interim, version-scoped):** `GET /internal/v1/agent-versions/{vid}/config` → AgentRuntimeConfig (Redis-cached) and `POST /internal/v1/agent-versions/{vid}/retrieve` `{query, k≤8}` → chunks. Service JWT: HS256, `aud=vkata:internal`, `iss=vkata-voice-engine`, `org` claim, ≤300 s. The call-scoped endpoints below (and the per-call session token) come with Phase 5/6 and will wrap these. See ADR 0006.

Prefix `/internal/v1`. Auth is a service JWT (`aud=internal`, short-lived, signed with `INTERNAL_SERVICE_SECRET`) **plus** the per-call session token, which pins `org_id` and `call_id`. Not exposed through the public ALB listener rule (path blocked at the ALB, and the api checks the audience).

| Method | Path | Purpose |
|---|---|---|
| POST | /internal/v1/voice-sessions | **Built in Phase 5.** `{token, stream_id?, provider_call_id?}`; the token from `extraHeaders` is the credential (no service JWT). 401 bad/expired token, 409 `call_not_live`; else the call → `in_progress` and → `{call_id, organization_id, agent_version_id, max_call_duration_s, languages}` |
| GET | /internal/v1/calls/{call_id}/session-config | Agent version config, contact first name + language, disclosure lines, limits (Redis-cached by agent_version_id) |
| POST | /internal/v1/calls/{call_id}/events | stream_started, stream_ended, error |
| POST | /internal/v1/calls/{call_id}/transcript-segments | Batch append |
| POST | /internal/v1/calls/{call_id}/turn-metrics | Batch append |
| POST | /internal/v1/calls/{call_id}/completed | Final flush: usage (STT s, tokens, TTS chars), end reason |
| POST | /internal/v1/calls/{call_id}/tools/retrieve-knowledge | `{query, k}` → chunks (org + agent scoped) |
| POST | /internal/v1/calls/{call_id}/tools/send-information | Creates a follow-up task |
| POST | /internal/v1/calls/{call_id}/tools/check-slots | `{date?}` → free times in the live calendar |
| POST | /internal/v1/calls/{call_id}/tools/book-slot | `{date, time, name?, details?}` → books it, or the nearest free times; a follow-up when agent booking is off |
| POST | /internal/v1/calls/{call_id}/tools/record-opt-out | Immediate suppression + revocation of consent |
| POST | /internal/v1/calls/{call_id}/tools/transfer-to-human | Plivo transfer (method to be verified, Phase 6) |
| POST | /internal/v1/calls/{call_id}/tools/end-call | Ends the call via the provider |

## WebSocket channels

| Path | Auth | Messages |
|---|---|---|
| `wss://api/api/v1/ws?token=<short-lived ws ticket>` | Ticket from `POST /api/v1/ws-ticket` (30 s, single use) | Client subscribes to `campaign:{id}`, `calls`, `followups`. The server checks org membership per subscription. Server events: `call.status_changed`, `campaign.progress`, `followup.created` |
| `wss://voice/ws/plivo` | Signed session token in Plivo `extraHeaders` | Plivo audio-stream protocol (handled by `PlivoFrameSerializer`) |
| `wss://voice/ws/browser-test` | BrowserTestSession token | Pipecat browser transport for the agent test console |
