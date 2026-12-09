# ADR 0007: Contacts, compliance gate and campaigns (Phase 4)

Status: accepted for Phase 4, 2026-11-30. Owner sign-off pending (phase approval). **Not legal advice:** every rule below needs review by Indian telecom/privacy counsel before real campaigns (decision D10).

Scope: consented contacts and campaigns that produce durable, compliant call jobs. **No real dialling.** The only telephony provider is `FakeProvider`; Plivo arrives in Phase 5.

## Regulatory facts this design rests on

Source: the TRAI gazette text of the Telecom Commercial Communications Customer Preference (Third Amendment) Regulations, 2026, notification No. RG-25/(25)/2023-QoS, 18 Sep 2026 (regulation 05 of 2026), `trai.gov.in/sites/default/files/2026-09/Regulation_18092026.pdf`, read 2026-11-29. The full summary with clause numbers is in [compliance.md](../compliance.md).

| Fact | Clause | Level |
|---|---|---|
| Calls placed by software or AI voice are **A2P calls** | 2(ea); memorandum §5 D | VERIFIED (gazette) |
| Senders must **declare A2P use and their CLI ranges** to the originating operator in advance; an undeclared A2P call is UCC. In force about 17 Nov 2026 | principal reg. 4 (substituted) | VERIFIED (gazette) |
| Series: 140xx promotional; 1600xx service/transactional for BFSI and government; **1601xx** service/transactional for other sectors, phased in (first phase: utilities, logistics, courier) | memorandum §5 D xii, §6 B | VERIFIED (gazette) |
| A2P calls **not** from a designated series may carry a termination charge up to ₹0.05/min | 35A | VERIFIED (gazette) |
| Explicit consent must be verified by or **registered in the DLT Consent Register** | 2(y) | VERIFIED (gazette) |
| Consent for a service call facilitating an ongoing purchase is valid **7 days** | 2(bh)(ii) | VERIFIED (gazette) |
| Schedule-II has **8 content categories** (1 banking/financial … 2 real estate … 8 food) and BLOCK PROMO; scrubbing is the **operator's** job | Schedule-II; 27(1)(a) | VERIFIED (gazette) |
| Complaint thresholds and bars (3+/5+ unique complaints in 10 days; 15-day bar on all resources, then 1-year blacklist) | 25, 21A | VERIFIED (gazette) |
| The amendment sets **no time-of-day window** | — | VERIFIED (absence in the text) |
| A sender-side DND/preference lookup API | — | **Not in the text; none found** |

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | One **pure gate**, `compliance.gate.is_callable(contact, campaign, number, profile, policy, now) -> GateResult`. No I/O, no LLM, rejects a naive `now`, returns **every** failing reason (stable codes + messages). | Same code at preflight, at start and before every dial; fully unit-testable (65-case matrix); the UI shows all blockers at once. |
| 2 | The gate runs at **start** (campaign-level reasons; a start with any non-time reason is 422 `campaign_not_ready` with `details.reasons`) and **again before every dial**, in the dispatcher's per-call transaction. No override switch exists. | Consent can be revoked, numbers suppressed, KYC changed between start and dial. |
| 3 | Series rules: `140` → {promotional}; `1600` → {service, transactional} and requires org `is_bfsi`; `1601` and `landline` → {service, transactional}; anything else (mobiles, foreign) → nothing, and cannot even be added as a calling number (422 `number_series_not_allowed`). 140/1600/1601 need org `dlt_pe_id` and an approved DLT header. | Wrong series = UCC regardless of consent. |
| 4 | Landline for service calls is allowed behind `ALLOW_LANDLINE_COMMERCIAL` (default **true for local testing**). | The text doesn't say whether non-1601 sectors may still use landlines. Legal question L1. Flip to false if counsel says no. |
| 5 | A2P: org `a2p_declaration_status=confirmed` (with a date) **and** the calling number `a2p_declared=true`. | Reg. 4 requires both the declaration and the CLI range. |
| 6 | Consent: one row per purpose (`promotional`/`service`/`transactional`) with source, `captured_at`, `expires_at` (set at capture from config: 180 days / 7 days / 30 min), evidence reference, `dlt_registered` + ref, revocation. Promotional consent must be DLT-registered while `REQUIRE_DLT_CONSENT_REGISTRATION=true` (default). Consent rows are **append-only** for the app role (column-level UPDATE only on `revoked_at`, `revoked_reason`). | 2(y), 2(bh)(ii). Evidence must not be rewritten. 180 days for promotional is a platform default (D6), not a TRAI number. |
| 7 | **No inferred consent.** 2(bh)(i) (no consent needed for an already-bought product) and 2(bb) "relationship" enquiries are not used: every category needs a consent record. | Legal question L2. Cheaper to relax later than to defend calls made on an inference. |
| 8 | DND/preferences: a `DndChecker` interface with **`FailClosedDnd`** (always "unknown") as the only real implementation. Promotional dials are blocked with `dnd_unverified`; service/transactional are not checked (preferences don't apply to them). Promotional campaigns must carry a Schedule-II content category. | No sender-side lookup exists (R5). Effect: **promotional campaigns cannot dial at all** until a lookup is integrated. |
| 9 | Suppression list per org (unique org+phone), reasons `opt_out`, `complaint`, `manual`, `erasure`, `invalid`. `record_opt_out()` adds the row, revokes every consent for the number and cancels queued calls **in one transaction**. `erasure` and `complaint` entries can't be removed (409). | Opt-out must be instant and permanent; a complaint proof must survive. |
| 10 | Calling window = platform (09:00–21:00) ∩ org window ∩ campaign window + weekdays, in the **contact's** time zone. Outside it, a job is requeued at the next allowed 15-minute slot (8-day horizon) instead of failing. | No TRAI window (G1); a conservative configurable default. |
| 11 | DPDP erasure (`POST /contacts/{id}/erase`, admin): name/email/custom fields/phone nulled on the contact and `calls.to_e164`, consents revoked, queued calls cancelled, number kept on the suppression list (reason `erasure`), audited. | Erasure must not lead to the person being called again. |
| 12 | Imports: CSV (sniffed delimiter, UTF-8 then cp1252) or XLSX, ≤10 MB, ≤50,000 rows. Upload → server-suggested column mapping → preview (every row validated and classified create/update/skip/error; nothing written) → confirm (202, Celery `contacts.import_file`) → counts + an error-report CSV (formula-injection safe). Confirm is idempotent; different options for the same import is 409. Consent for a whole file is an explicit attestation with evidence. | Big files must not block a request; users see every problem before anything is saved. |
| 13 | Campaign lifecycle `draft → scheduled/running → paused → stopping → stopped`, `running → completed`. Only a draft is fully editable; live campaigns can change name, description, priority, max_concurrent. The agent version is **pinned** at create (re-pin explicitly). | A running campaign must not change under its contacts. |
| 14 | Start/schedule take an **Idempotency-Key** (`idempotency_keys` table, scoped per org). Jobs are created under the campaign row lock with `INSERT … SELECT … ON CONFLICT DO NOTHING` (unique campaign+contact, unique call idempotency key). A replay returns the original response; a second start with a new key is 409 `campaign_already_launched`. | Double clicks, retries and two managers can't create duplicate calls. |
| 15 | Jobs: `campaign_contacts` (one per contact) + `calls` (one per attempt). Partial unique indexes: one active call per job, and **one in-flight call per phone number** across the org (queued calls excluded, so a contact can wait in two campaigns but is never rung twice at once). | Durable, inspectable state; the database enforces the invariants. |
| 16 | Dispatcher (Celery beat every 2 s, `campaigns.dispatch`, expires = interval) reads a **global registry** of running campaigns (ids only, no RLS), then works **per org under tenant context**. It claims queued calls with `FOR UPDATE SKIP LOCKED` → `validating` (the claim). Per call, in its own transaction: re-gate → time-only reasons requeue at the next window → number-in-flight requeues +5 min → **Redis CPS token** (`vkata:cps:{provider}:{second}`, fails closed if Redis is down) → **slot lease** in `call_slots` under `pg_advisory_xact_lock(hashtext('call_slots:'||provider))`, checked against provider, org and campaign limits → `initiating`, commit. The provider dial happens **after** the commit, outside any transaction. | Works on RDS without BYPASSRLS; parallel workers can't exceed limits (mutation-tested: removing the lock fails the concurrency tests). |
| 17 | Limits: provider 50 concurrent / 2 CPS (Plivo India defaults, ADR 0001), org default 2 concurrent (`organizations.max_concurrent_calls` overrides), campaign `max_concurrent`. Slot leases expire after 30 min; `validating` claims older than 5 min (DB clock) are requeued. | A crashed worker can't leak capacity forever. |
| 18 | Call state machine with ranks (queued 0 … in_progress 5, terminal 9). Provider facts may skip ahead; older events are recorded with `ignored=true`; repeats are no-ops. Every event is appended to `call_events` (SELECT/INSERT only). | Webhooks arrive late, twice and out of order. |
| 19 | Retry policy: on `no_answer`/`busy`/`failed` (configurable `retry_on`) and attempts < `max_attempts`, a new call row is queued at `now + retry_interval_min`; the gate (and window) applies again when it is due. A provider rejection counts as an attempt. | Bounded, auditable retries. |
| 20 | `FakeProvider` outcome by the number's last digit: 0–5 completed, 6 no answer, 7 busy, 8 failed, 9 rejected at dial; events are scheduled through Celery (`telephony.fake_event`, 2 s steps). `TELEPHONY_PROVIDER=fake` is refused in staging/production. | Deterministic end-to-end runs and tests with no PSTN. |

## Verified on this machine

- pytest 398 passed (gate matrix, duplicate start, concurrency/CPS under parallel workers, paused/stopped dispatch nothing, imports, consent, erasure, RLS on all 12 new tenant tables); vitest 45 passed.
- Live run against the stack (API + worker + beat + FakeProvider), 2026-11-30: start refused with all four missing items listed → a mobile number refused as calling number → after setup, preflight 4/4 callable → start 202, replay 202 with the same 4 jobs, new key 409 → the worker never exceeded 2 calls in flight → outcomes completed 2, no answer 1, busy 1 (retry queued) → stop cancelled the waiting retry → the opted-out contact was never dialled.

## Risks and legal questions

| # | Item |
|---|---|
| L1 | May non-BFSI sectors outside the 1601 phase (e.g. real estate) still make **service** calls from landlines? Controlled by `ALLOW_LANDLINE_COMMERCIAL`. |
| L2 | Is a 2(bb) "relationship" (enquiry within 7 days) inferred consent for promotional calls? We say no. |
| L3 | DLT Consent Register: how a sender registers consent taken outside DLT, and with which operator. We only store `dlt_registered` + a reference the org enters. |
| L4 | No sender-side DND/preference lookup (R5) → promotional calling is blocked. Needs the operator/DLT scrubbing route from Plivo or Tata DLT. |
| L5 | KYC, A2P declaration, DLT IDs and header approval are **self-attested** by the org admin; the platform does not verify them with the operator. Platform-admin review is Phase 8+. |
| L6 | Promotional consent validity of 180 days is our default, not a TRAI number. |
| R-a | RDS has no BYPASSRLS for the app role: the dispatcher depends on the two global tables (`dispatch_registry`, `call_slots`) holding ids only. Keep it that way. |
| R-b | Dial after commit: if the worker dies between commit and dial, the call sits in `initiating` until the lease expires (30 min) — no double dial, but a delayed one. Phase 5 adds reconciliation against the provider. |
| R-c | Retryable provider errors count as attempts, so a provider outage can exhaust `max_attempts`. Revisit with real Plivo errors in Phase 5. |
| R-d | Constraint names are double-prefixed (`ck_campaigns_ck_campaigns_status`) since Phase 2 because migrations pass full names through the `ck_%(table)s_%(name)s` convention. Cosmetic and consistent; fix with `op.f()` in a later cleanup migration if wanted. |
