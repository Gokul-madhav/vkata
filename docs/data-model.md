# Data model

Status: Phase 0 draft · 2026-11-25 · Phase 2 tables built (migration 0002, ADR 0005): users (+ `full_name`, `session_version`, `password_changed_at`, `last_login_at`), organizations, organization_members, invitations, refresh_tokens, audit_logs. Phase 3 tables built (migration 0003, ADR 0006): agents (draft JSONB + `draft_revision`), agent_versions (immutable: grants + trigger), knowledge_documents, knowledge_chunks (`vector(1536)`, HNSW cosine). Phase 4 tables built (migration 0004, ADR 0007): org_compliance_profiles, phone_numbers, contacts, contact_tags, contact_consent_records (append-only except revocation), contact_imports, suppression_list, campaigns, campaign_contacts, calls, call_events (append-only), idempotency_keys, plus global `dispatch_registry` and `call_slots`; `organizations.max_concurrent_calls`. Phase 5 tables built (migration 0005, ADR 0002): call_webhook_events (raw provider callbacks, unique provider + dedupe_key, `signature_valid`; app may update only processing fields and, for erasure, the payload), recordings (provider recording → S3 copy, status recording/pending/stored/failed/deleted); calls gain provider_request_id, billed_duration_s, cost_amount/currency, hangup_source, stream_id, last_provider_event_at; the app may extend `call_slots.expires_at`. IDs are UUIDv4 for now (see ADR 0005). This is the target schema. Tables are created incrementally per phase (see the "Phase" column).

## 1. Conventions

- **PK**: `id UUID` (UUIDv7 generated in app, which keeps inserts index-friendly).
- **Tenant key**: `organization_id UUID NOT NULL` on every tenant table, with an FK to `organizations`. It is the first column of most composite indexes.
- **Timestamps**: `created_at`, `updated_at` as `timestamptz`, stored in UTC.
- **Soft delete** (`deleted_at`) only on: contacts, agents, campaigns, knowledge_documents. Calls, events, and audit rows are never soft-deleted. They are deleted only by retention or DPDP jobs.
- **Enums**: Postgres enums are avoided. We use `text` + `CHECK` constraints, mirrored by Python `StrEnum` in `shared-schemas`, because they are easier to migrate.
- **Money**: `numeric(12,4)` + `currency char(3)`.
- **Phone numbers**: stored E.164 (`text`, validated). Logs show only the masked form.

## 2. ER diagram

```mermaid
erDiagram
  users ||--o{ organization_members : has
  organizations ||--o{ organization_members : has
  organizations ||--o{ invitations : issues
  users ||--o{ refresh_tokens : owns
  organizations ||--|| org_compliance_profiles : has
  organizations ||--o{ phone_numbers : rents

  organizations ||--o{ agents : owns
  agents ||--o{ agent_versions : publishes
  agents ||--o{ knowledge_documents : uses
  knowledge_documents ||--o{ knowledge_chunks : split_into

  organizations ||--o{ contacts : owns
  contacts ||--o{ contact_tags : tagged
  contacts ||--o{ contact_consent_records : consents
  organizations ||--o{ contact_imports : runs
  organizations ||--o{ suppression_list : maintains

  organizations ||--o{ campaigns : runs
  agent_versions ||--o{ campaigns : used_by
  campaigns ||--o{ campaign_contacts : targets
  contacts ||--o{ campaign_contacts : in
  campaign_contacts ||--o{ calls : attempts
  phone_numbers ||--o{ calls : from_number
  agent_versions ||--o{ calls : spoken_by

  calls ||--o{ call_events : transitions
  calls ||--o{ call_webhook_events : receives
  calls ||--o| transcripts : has
  transcripts ||--o{ transcript_segments : contains
  calls ||--o{ recordings : has
  calls ||--o| call_analytics : analysed
  call_analytics ||--o{ call_analytics_corrections : corrected_by
  calls ||--o{ call_turn_metrics : measures
  calls ||--o{ followup_tasks : creates
  contacts ||--o{ followup_tasks : about
  users ||--o{ followup_tasks : assigned

  organizations ||--o{ integrations : configures
  organizations ||--o| subscriptions : subscribes
  organizations ||--o{ usage_records : accrues
  organizations ||--o{ audit_logs : logs
  organizations ||--o{ idempotency_keys : uses

  users {
    uuid id PK
    citext email UK
    text password_hash
    timestamptz email_verified_at
    bool is_active
  }
  organizations {
    uuid id PK
    text name
    text slug UK
    text timezone
    jsonb settings
    int recording_retention_days
    int transcript_retention_days
  }
  organization_members {
    uuid id PK
    uuid organization_id FK
    uuid user_id FK
    text role
  }
  invitations {
    uuid id PK
    uuid organization_id FK
    citext email
    text role
    text token_hash UK
    timestamptz expires_at
    timestamptz accepted_at
    timestamptz revoked_at
  }
  refresh_tokens {
    uuid id PK
    uuid user_id FK
    uuid family_id
    text token_hash UK
    timestamptz expires_at
    timestamptz used_at
    timestamptz revoked_at
  }
  org_compliance_profiles {
    uuid organization_id PK
    text kyc_status
    text kyc_document_type
    text a2p_declaration_status
    date a2p_declared_at
    text dlt_pe_id
    text dlt_tm_id
    bool is_bfsi
    text bfsi_regulator
  }
  phone_numbers {
    uuid id PK
    uuid organization_id FK
    text e164 UK
    text provider
    text series
    text_array allowed_categories
    text dlt_header_status
    text status
  }
  agents {
    uuid id PK
    uuid organization_id FK
    text name
    jsonb draft_config
    uuid current_version_id FK
  }
  agent_versions {
    uuid id PK
    uuid organization_id FK
    uuid agent_id FK
    int version_no
    jsonb config
    text prompt_template_version
    text_array languages
    text stt_provider
    text llm_provider
    text tts_provider
    timestamptz published_at
    uuid published_by FK
  }
  knowledge_documents {
    uuid id PK
    uuid organization_id FK
    uuid agent_id FK
    text kind
    text s3_key
    text mime
    bigint size_bytes
    text sha256
    text status
    text error
  }
  knowledge_chunks {
    uuid id PK
    uuid organization_id FK
    uuid agent_id FK
    uuid document_id FK
    int seq
    text content
    vector embedding
    text embedding_model
    int token_count
  }
  contacts {
    uuid id PK
    uuid organization_id FK
    text phone_e164
    text name
    text language
    text timezone
    text status
    jsonb custom_fields
  }
  contact_tags {
    uuid contact_id FK
    uuid organization_id FK
    text tag
  }
  contact_consent_records {
    uuid id PK
    uuid organization_id FK
    uuid contact_id FK
    text purpose
    text channel
    text source
    timestamptz captured_at
    timestamptz expires_at
    timestamptz revoked_at
    text evidence_ref
  }
  contact_imports {
    uuid id PK
    uuid organization_id FK
    text s3_key
    jsonb column_mapping
    text status
    int rows_total
    int rows_ok
    int rows_failed
    text error_report_s3_key
  }
  suppression_list {
    uuid id PK
    uuid organization_id FK
    text phone_e164
    text reason
    text source
    uuid source_call_id
    timestamptz created_at
  }
  campaigns {
    uuid id PK
    uuid organization_id FK
    uuid agent_version_id FK
    text name
    text call_category
    text status
    timestamptz start_at
    text timezone
    time window_start
    time window_end
    int max_concurrent
    int max_attempts
    int retry_interval_min
    jsonb retry_policy
    int priority
  }
  campaign_contacts {
    uuid id PK
    uuid organization_id FK
    uuid campaign_id FK
    uuid contact_id FK
    text status
    int attempts
    timestamptz next_attempt_at
    text last_outcome
    text blocked_reasons
  }
  calls {
    uuid id PK
    uuid organization_id FK
    uuid campaign_contact_id FK
    uuid contact_id FK
    uuid agent_version_id FK
    uuid phone_number_id FK
    int attempt_no
    text direction
    text provider
    text provider_call_id
    text from_e164
    text to_e164
    text status
    text outcome
    text idempotency_key UK
    timestamptz queued_at
    timestamptz answered_at
    timestamptz ended_at
    int duration_s
    int billed_duration_s
    numeric provider_cost
    text hangup_cause
    jsonb error
  }
  call_events {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    text from_status
    text to_status
    text source
    text reason
    timestamptz occurred_at
  }
  call_webhook_events {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    text provider
    text event_type
    text dedupe_key
    jsonb payload
    bool signature_valid
    timestamptz received_at
    timestamptz processed_at
    text process_error
  }
  transcripts {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    text language_detected
    text status
  }
  transcript_segments {
    uuid id PK
    uuid organization_id FK
    uuid transcript_id FK
    int seq
    text speaker
    int start_ms
    int end_ms
    text text
    text language
    real confidence
  }
  recordings {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    text provider_recording_id
    text provider_url
    text s3_key
    int duration_s
    text status
    text error
  }
  call_turn_metrics {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    int turn_no
    int vad_stop_ms
    int stt_final_ms
    int llm_first_token_ms
    int tts_first_byte_ms
    int first_audio_out_ms
    int total_ms
  }
  call_analytics {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    jsonb result
    text buying_intent
    text sentiment
    int satisfaction_score
    text outcome
    text next_action
    text model
    text prompt_version
    timestamptz analysed_at
  }
  call_analytics_corrections {
    uuid id PK
    uuid organization_id FK
    uuid call_analytics_id FK
    text field
    jsonb ai_value
    jsonb corrected_value
    uuid corrected_by FK
    text note
    timestamptz created_at
  }
  followup_tasks {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    uuid contact_id FK
    uuid assignee_id FK
    text kind
    text status
    text priority
    timestamptz due_at
    timestamptz callback_at
    text source_rule
  }
  integrations {
    uuid id PK
    uuid organization_id FK
    text kind
    text status
    jsonb config
    bytea secret_ciphertext
  }
  subscriptions {
    uuid id PK
    uuid organization_id FK
    text plan_code
    text status
    timestamptz current_period_end
    jsonb limits
  }
  usage_records {
    uuid id PK
    uuid organization_id FK
    uuid call_id FK
    text metric
    numeric quantity
    text unit
    numeric cost
    text currency
    date usage_date
  }
  audit_logs {
    uuid id PK
    uuid organization_id FK
    uuid actor_user_id FK
    text action
    text entity_type
    uuid entity_id
    jsonb before
    jsonb after
    inet ip
    text request_id
    timestamptz created_at
  }
  idempotency_keys {
    uuid id PK
    uuid organization_id FK
    text scope
    text key
    text request_hash
    int response_status
    jsonb response_body
    timestamptz expires_at
  }
```

## 3. Key relationships

- **Agent → versions.** `agents.draft_config` is mutable. `POST /agents/{id}/publish` snapshots it into `agent_versions.config` (JSONB) plus typed columns for filterable fields. Campaigns and calls point at an `agent_version_id`, never at the agent, so a live campaign is unaffected by draft edits. Immutability is enforced by a `BEFORE UPDATE` trigger that raises on any update to `agent_versions`.
- **Campaign → campaign_contacts → calls.** `campaign_contacts` is the durable **job**: one row per (campaign, contact), carrying attempt count and the next attempt time. Each dial attempt is one `calls` row. Retries create new `calls` rows with `attempt_no + 1`.
- **Calls → events.** `call_events` is the append-only state history, written in the same transaction as `calls.status`.
- **Webhooks.** Every inbound provider callback is stored raw in `call_webhook_events` **before** processing. `call_id` is nullable, so unmatched events are still kept.
- **Analytics → corrections.** AI output in `call_analytics` is never updated after a successful analysis. Human edits are rows in `call_analytics_corrections`. The effective value of a field is the latest correction, falling back to the AI value. Corrections form the evaluation dataset.
- **Consent** is per contact, per **purpose** (promotional / service / transactional), and per **channel** (`voice`). The compliance gate looks for a record that is unrevoked, unexpired, and matches the campaign's category.

## 4. Critical constraints

| Constraint | Definition | Why |
|---|---|---|
| One active call per job | `CREATE UNIQUE INDEX uq_calls_active_per_job ON calls (campaign_contact_id) WHERE status IN ('queued','validating','initiating','ringing','answered','in_progress')` | A contact can never have two simultaneous calls in a campaign, even if Redis locks fail |
| One in-flight call per phone per org | `uq_calls_in_flight_per_phone`: `UNIQUE (organization_id, to_e164) WHERE status IN ('validating','initiating','ringing','answered','in_progress')` (queued excluded, so a contact may wait in two campaigns) | Never ring one person twice at once (as built, Phase 4) |
| Call idempotency | `UNIQUE (idempotency_key)` where key = `call:{campaign_contact_id}:{attempt_no}` | A worker crash and retry cannot dial twice |
| Job uniqueness | `UNIQUE (campaign_id, contact_id)` on campaign_contacts | Duplicate `start` creates no duplicate jobs |
| Webhook dedupe | `UNIQUE (provider, dedupe_key)` on call_webhook_events. `dedupe_key` = provider event id if present, else `sha256(event_type + CallUUID + status + timestamp field)` | Retried callbacks are idempotent |
| Provider call id | `UNIQUE (provider, provider_call_id) WHERE provider_call_id IS NOT NULL` | Map callbacks to exactly one call |
| Contact uniqueness | `UNIQUE (organization_id, phone_e164) WHERE deleted_at IS NULL` | Dedupe on import |
| Suppression | `UNIQUE (organization_id, phone_e164)` | Idempotent opt-out |
| Membership | `UNIQUE (organization_id, user_id)` | — |
| Version numbering | `UNIQUE (agent_id, version_no)` | — |
| Analysis per call | `UNIQUE (call_id)` on call_analytics | Re-analysis creates a new prompt-version row only through an explicit eval path (stored separately) |
| Idempotency keys | `UNIQUE (organization_id, scope, key)` | API-level idempotency for POSTs |

## 5. Indexes (beyond PK/FK)

- `calls (organization_id, created_at DESC)`, `calls (organization_id, campaign_id, status)`, `calls (organization_id, outcome)`, `calls (status, updated_at)` (reconciliation scan).
- `campaign_contacts (campaign_id, status, next_attempt_at)` (dispatcher; `FOR UPDATE SKIP LOCKED`).
- `call_analytics (organization_id, buying_intent)`, `(organization_id, sentiment)`.
- `contacts (organization_id, status)`, GIN on `contacts.custom_fields`, `contact_tags (organization_id, tag)`.
- `contact_consent_records (contact_id, purpose, expires_at)`.
- `followup_tasks (organization_id, status, due_at)`, `(assignee_id, status)`.
- `knowledge_chunks`: **HNSW** on `embedding vector_cosine_ops` plus a btree on `(organization_id, agent_id)`. Queries always filter by org and agent first. Embedding dimension is fixed per embedding model and recorded in `embedding_model`.
- `audit_logs (organization_id, created_at DESC)`, `usage_records (organization_id, usage_date, metric)`.

## 6. Row Level Security plan

1. Every tenant table: `ALTER TABLE … ENABLE ROW LEVEL SECURITY; ALTER TABLE … FORCE ROW LEVEL SECURITY;`
2. Policy: `USING (organization_id = current_setting('app.current_org_id', true)::uuid)` with the same `WITH CHECK`.
3. The app connects as role `app_user` (not the owner, no `BYPASSRLS`). Each request or task opens a transaction and runs `SET LOCAL app.current_org_id = '<uuid>'` from the resolved membership. If the setting is missing, `current_setting(..., true)` returns NULL and every row is hidden, so queries fail closed.
4. **As built (Phase 4, ADR 0007 #16): no BYPASSRLS role.** The dispatcher reads two global id-only tables without RLS (`dispatch_registry`: running campaigns per org; `call_slots`: concurrency leases) and does all other work per org under `SET LOCAL app.current_org_id`. Keep those two tables free of personal data. Retention jobs (Phase 7) should follow the same pattern.
5. Migrations run as the owner role `app_migrator`.
6. Global tables without RLS: `users`, `refresh_tokens` (accessed by user id), `organizations` (access via membership check), `phone_numbers` is tenant-scoped with RLS but `e164` is globally unique, `dispatch_registry` and `call_slots` (ids only).
7. Tests: raw SQL without `SET LOCAL` returns 0 rows, and a session with org A cannot read or insert org B rows.

The app-layer `TenantRepository` (always filters by `organization_id`) stays the primary guard. RLS is defence in depth.

## 7. Retention (DPDP)

Per-org settings: `recording_retention_days` (default 90), `transcript_retention_days` (default 180). A nightly worker deletes S3 objects and rows past retention, and writes an audit row. A contact deletion request removes PII from `contacts` and transcripts, keeps anonymised call aggregates, and **keeps the suppression entry**, which is needed to honour the opt-out. Defaults are pending legal review (see compliance.md).
