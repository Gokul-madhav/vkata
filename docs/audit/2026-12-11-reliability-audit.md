# Production reliability audit: 11 Dec 2026

**Scope:** api, worker/beat, voice-engine, PostgreSQL, Redis, Plivo integration, storage (MinIO/S3), web.
**Method:** read the code along the life of a call (campaign start → dispatch → gate → dial → webhooks → voice session → hangup → recording → analysis → usage). Checked the local database for stuck rows. Ran the test suite before and after the fixes.
**Not covered:** real PSTN calls under load. Load results below come from the dispatcher with the fake provider, not from Plivo or Sarvam (section 6).

This report lists the problems as they were **before** any change. What was fixed, and the test results, are in [section 8](#8-fixes-made-and-test-results).

## 1. Summary

| Severity | Count | Main themes |
|---|---|---|
| Critical | 2 | An opt-out can be lost while the caller is told it was saved; calling hours can be bypassed through a contact's time zone |
| High | 4 | Provider errors use up a contact's attempts; stored webhooks never processed after a Redis blip; calls stuck forever once their slot is gone; dialling can exceed voice-engine capacity |
| Medium | 7 | Plan minutes overrun; AI usage lost on a crash; wrong timestamps when the worker is behind; reconciler load; session token replay; DB connection churn; Redis file corruption |
| Low | 5 | Smaller gaps |

**What already works well (checked in the code):**

- Every status change goes through one state machine (`calls/state.py`). It locks the row, ignores late or out-of-order events, never changes a final state, and writes the history row in the same transaction.
- A dial whose outcome is unknown is never dialled again.
- Webhooks: our own HMAC on the URL **and** Plivo's V3 signature are both checked. Raw rows are stored and de-duplicated per provider event.
- Tenancy: every tenant table has `FORCE ROW LEVEL SECURITY` (a test checks this), the app role has `NOBYPASSRLS`, and internal endpoints are pinned to one org **and** one call.
- The compliance gate is pure code with no override switch. It runs again before every dial, and DND fails closed for promotional calls.
- Concurrency slots live in Postgres behind an advisory lock. The CPS meter fails closed when Redis is down. Production refuses unsafe settings (fake provider, silent recording, http callbacks).
- Billing is worked out from the call rows. A replayed webhook cannot bill a call twice.

## 2. Critical

### C1. A caller's opt-out can be lost, and the agent still tells them it was saved

- **Files:** `apps/voice-engine/voice_engine/conversation/session.py` (`record_opt_out`), `apps/api/app/api/internal_calls.py` (`completed`)
- **Reproduce:** the api is slow or unreachable for about 8 s (2 tries × `TOOL_TIMEOUT_S` 4 s) while the caller says "don't call me again". Both tool calls fail, so `ok=False`. The note sent back to the AI still says *"The number will not be called again"*, so the agent confirms it to the caller. Nothing is stored. The end reason `opt_out` reaches `/completed`, but nothing acts on it. Call analysis has no opt-out signal either.
- **Impact:** the number stays callable after the person withdrew consent (TCCCPR, DPDP). This is a complaint and penalty risk, and the agent told the caller something untrue.
- **Fix:** (1) when saving fails, give the AI a truthful note. (2) `/completed` with end reason `opt_out` records the opt-out on the server as a backstop. It is idempotent, and the voice-engine already retries `/completed`.

### C2. Calling hours (09:00–21:00) can be bypassed through a contact's time zone

- **Files:** `apps/api/app/modules/compliance/gate.py` (`_time_reasons`), `contacts/imports.py` (the `timezone`/`tz` column)
- **Reproduce:** import a contact with `tz=America/Los_Angeles`. At 09:30 in Los Angeles (23:00 IST) the gate allows the call. Only +91 numbers can be called (`normalize_in`), so the person is in India and gets a call at 11 pm.
- **Impact:** calls outside the platform window. The production settings check already says the window "must stay within 09:00-21:00 IST", but the gate checks it in the contact's zone.
- **Fix:** always check the platform window in **IST** as well. Org and campaign windows still use the contact's zone. The rule can only get stricter.
- **External check needed:** docs/compliance.md G1 notes that the 3rd Amendment does not itself set calling hours. The 09:00–21:00 IST floor is the platform's own policy. Ask counsel to confirm.

## 3. High

### H1. Temporary provider errors use up a contact's attempts and fail the whole batch

- **Files:** `campaigns/dispatcher.py` (`dial`, `_process_call`, `on_call_ended`)
- **Reproduce:** Plivo answers 429 (API rate limit) or 403 "Concurrency Limit Breached", or cannot be reached. The call becomes `failed` (retryable) and its attempt counts. The pass goes on dialling the rest of the batch (up to 20), which fail the same way. With `max_attempts=1` the contact is closed as `done` without its phone ever ringing. Otherwise the retry waits the campaign's full `retry_interval_min`.
- **Impact:** contacts silently lost during short provider trouble. Campaign results look worse than they are.
- **Fix:** a dial that never reached the provider (`retryable and not ambiguous`) does not use up an attempt. It is retried after 1 minute, at most 3 times (new setting `DIAL_ERROR_RETRIES`). The campaign's pass stops at the first such error.

### H2. Stored webhooks are never processed after a Redis hiccup or worker error

- **Files:** `telephony/router.py`, `telephony/processing.py` (`record_webhook`), `worker/tasks/telephony.py`
- **Reproduce:** (a) Redis is down when a callback arrives. The row is committed, `tasks.enqueue` raises, and Plivo gets a 500. If Plivo retries, `record_webhook` sees a duplicate and returns `None`, so nothing is enqueued and the row is never processed. (b) `telephony.process_webhook` hits a short database error. It has no retry, so the row stays unprocessed. (c) Same for `fetch_recording` messages lost with the broker.
- **Impact:** the call status is eventually fixed by the reconciler (when the call still has a slot). **Recordings are never copied**, though, because no job ever looks again. Lost recordings and untidy data.
- **Fix:** a duplicate callback re-enqueues its row if that row is still unprocessed. A failed enqueue is logged and still answers 200 (the row is stored safely). `process_webhook` retries with backoff. A new repair pass (beat, every 5 min) processes old unprocessed rows and re-queues pending recordings.

### H3. Calls stuck forever once their concurrency slot is gone

- **Files:** `campaigns/dispatcher.py` (`dispatch_once` deletes expired slots), `telephony/reconcile.py` (finds calls **only** through `call_slots`)
- **Evidence (local database):** call `2c1f5e11…` has been in `answered` since 30 Nov 16:24. It has no slot, so no job will ever look at it.
- **Reproduce:** the reconciler is down for longer than `CALL_SLOT_LEASE_S` (30 min), or the call was placed by a script with no slot. The dispatcher deletes the expired slot, and the call is invisible from then on.
- **Impact:** (1) the call never ends, so it is never analysed and its webhook event never goes out. (2) The **number is treated as "already on a call" forever**: the dispatcher's busy-number check counts it, so every campaign call to that number is pushed back by 5 minutes, again and again.
- **Fix:** the dispatcher no longer deletes expired slots. They are already ignored for capacity, and the reconciler settles them (live → extend, ended → settle, lost → fail). The repair pass also gives in-flight calls with no slot a slot that has already expired, so the reconciler takes them over.

### H4. Dialling capacity is not tied to voice-engine capacity

- **Files:** `core/settings.py` (`PROVIDER_MAX_CONCURRENT=50`), `voice_engine/settings.py` (`MAX_SESSIONS_PER_TASK=20`), `docker-compose.yml` (one voice-engine)
- **Reproduce:** more than 20 answered calls at once on one voice-engine. The extra WebSockets are refused (1013), so the person hears silence and the call hangs up. The hangup turns `answered` into **`completed`**, which is not retried and is billed.
- **Impact:** at scale, real customers get dead air. The calls are counted as completed conversations.
- **Fix (config, documented):** keep `PROVIDER_MAX_CONCURRENT` (and every org limit) ≤ voice-engine replicas × `MAX_SESSIONS_PER_TASK`. Today that is safe only because `ORG_DEFAULT_MAX_CONCURRENT=2`. **Recommended later (not done, it changes outcomes):** report a hangup of a call that never reached `in_progress` as `failed: voice stream never connected`.

## 4. Medium

| # | Finding | Files | Impact | Recommended fix |
|---|---|---|---|---|
| M1 | Plan minutes count only **ended** calls. An org near its limit can start N parallel calls and overrun by up to N × (max length) | `billing/service.py` (`minutes_used`) | Free minutes past the plan | Count in-flight calls at their maximum length when checking the limit (Phase 10) |
| M2 | AI usage (STT/LLM/TTS) and the last ≤5 s of transcript are lost if the voice-engine crashes or the api is unreachable at call end (2 tries, in memory only) | `session.py` `finally`, `reporting.py` | AI cost under-reported | Persist a final report locally and retry, or flush usage with each transcript flush |
| M3 | Status times use **processing** time, not Plivo's `EndTime`. When the worker is behind, `ended_at`/`duration_s` drift. `apply_transition` also overwrites Plivo's `Duration` with our own value | `processing.py`, `state.py` | Wrong durations shown (billing uses `billed_duration_s`, so it is not affected) | Pass the payload's `EndTime` as `occurred_at` |
| M4 | The reconciler asks Plivo about **every** call that has been live > 120 s, every minute (2 GETs each). With 50 live calls that is ~100 Plivo API calls a minute | `reconcile.py` | Plivo API rate limit (unverified) | Skip `in_progress` calls younger than their max length |
| M5 | The voice session token (120 s) is accepted again while the call is `in_progress`, so a replay opens a second pipeline on the same call | `api/internal.py` `open_voice_session` | Two agents on one call (needs a leaked token) | Accept a token once (Redis `SET NX` on its signature) |
| M6 | Worker tasks use `NullPool`: every task and every dispatcher pass opens new Postgres connections | `worker/tasks/*` | Connection churn at scale; Postgres `max_connections` | PgBouncer or a pooled engine per worker process (Phase 10) |
| M7 | **Seen today:** Redis's append-only file was corrupted (half-written record after an unclean shutdown). Redis restart-looped, so no dispatching and no webhook processing until it was fixed by hand | `docker-compose.yml` redis | The whole platform stops | Locally: runbook added. AWS: managed Redis (ElastiCache) with Multi-AZ |

## 5. Low

| # | Finding | Recommended fix |
|---|---|---|
| L1 | `DIAL_ALLOWLIST` numbers can get a test call from **any** org | Refuse a non-empty `DIAL_ALLOWLIST` outside local/test (done) |
| L2 | Test calls skip the "number already on a call" check | Reuse the dispatcher's check |
| L3 | Recordings stay in `recording` for ever if Plivo never sends the callback (2 rows locally) | Mark `failed` after `RECORDING_MAX_S` + 1 h |
| L4 | `_free_capacity` counts expired slots, unlike `acquire_slot` | Filter by `expires_at` (done, needed for H3) |
| L5 | A manager can remove a caller's own `opt_out` suppression. The gate still blocks the number (consent revoked), so this is only an audit concern | Lock `opt_out` like `erasure`/`complaint` once counsel confirms |

## 6. Load and failure tests

| Test | How | Result |
|---|---|---|
| Parallel dispatchers: no double claim, slot and CPS limits hold | Existing tests `test_concurrency_limits_hold_under_parallel_dispatchers`, `test_cps_limit_holds_under_parallel_dispatchers` | Pass (section 8) |
| Redis down | Seen for real today (corrupted AOF) | Worker reconnected by itself once Redis was back; CPS failed closed (nothing dialled). H2 covers the lost-enqueue path |
| Duplicate / out-of-order webhooks | Existing state-machine and telephony tests, plus new tests | Pass |
| Real concurrent PSTN calls, Sarvam/Claude latency under load, voice-engine memory per session | **Not run.** This needs real Plivo numbers, vendor credit, and a staging host | **Open.** Must be done in Phase 10 before any production claim |

**No production-readiness claim is made.** These still need evidence: a real multi-call load test, voice-engine memory per session, Plivo API rate limits, and whether Plivo retries callbacks after a 5xx.

## 7. Compliance items that need outside confirmation

1. The 09:00–21:00 IST calling window (C2): the platform's own policy, not a 3rd Amendment rule. Ask counsel.
2. DND scrubbing: promotional calls stay blocked until a real DND lookup exists (`FailClosedDnd`). Confirm how the operator (OAP) scrubs numbers.
3. Recording consent wording and AI disclosure wording: legal sign-off.
4. Whether DLT consent registration is required for service calls.
5. Whether a manager may ever remove a caller's own opt-out (L5).
6. Plivo: does it retry status callbacks after a 5xx, and what are its API rate limits?

## 8. Fixes made and test results

### What was changed

| Finding | Change | Files |
|---|---|---|
| C1 | The agent no longer says "won't be called again" when saving failed. `/completed` with end reason `opt_out` suppresses the number if it isn't already (no duplicate audit row) | `voice_engine/conversation/session.py`, `api/internal_calls.py` |
| C2 | The platform window is also checked in IST (`Policy.window_timezone`). Org and campaign windows are unchanged | `compliance/gate.py`, `docs/compliance.md` G1 |
| H1 | A dial that never reached the person (`retryable and not ambiguous`) is redialled after 1 min with the same attempt number, up to `DIAL_ERROR_RETRIES` (3). The pass stops at the first such refusal | `campaigns/dispatcher.py`, `core/settings.py`, `.env.example` |
| H2 | A repeat of a callback that is still unprocessed after 30 s is enqueued again. A failed enqueue still returns 200 (or the XML for the Answer URL). `process_webhook` retries 5 times. New `telephony.repair` | `telephony/processing.py`, `telephony/router.py`, `worker/tasks/telephony.py`, `telephony/repair.py` (new), `worker/schedulers/beat.py` |
| H3, L4 | The dispatcher keeps expired slots (they stop counting for capacity). `_free_capacity` ignores expired slots. `telephony.repair` gives slot-less in-flight calls an already-expired slot | `campaigns/dispatcher.py`, `telephony/repair.py` |
| L1 | Production refuses to start with `DIAL_ALLOWLIST` set | `core/settings.py` |
| M7 | Runbook for a corrupted Redis file | `docs/runbooks/redis-recovery.md` |
| H4, M1–M6, L2, L3, L5 | **Not changed.** Recommendations only (section 3–5). They change outcomes, billing or infrastructure and need your decision |

No new service, container or table. One new beat task (`telephony.repair`) and one new setting (`DIAL_ERROR_RETRIES`).

### Test results

| Check | Before | After |
|---|---|---|
| Python tests (`pytest`, real Postgres + Redis) | 662 passed | **671 passed**, 1 skipped (the opt-in load test) |
| `mypy --strict` (api, worker, voice-engine, shared) | not run before | no issues (230 files) |
| `ruff check apps packages` | not run before | all passed. `ruff check .` and `ruff format --check .` report 2 problems in `scripts/tunnel.py`, which existed before this work and was not changed |

New tests: `test_platform_window_also_holds_in_india_whatever_the_contacts_zone`, `test_provider_refusal_redials_without_using_an_attempt`, `test_provider_refusals_are_redialled_a_limited_number_of_times`, `test_lost_webhook_task_is_enqueued_again_on_the_providers_retry`, `test_broker_down_still_answers_200_and_repair_processes_the_row`, `test_call_without_a_slot_is_handed_to_the_reconciler`, `test_opt_out_end_reason_suppresses_the_number_if_the_tool_never_got_through`, `test_process_webhook_retries_a_database_error`, `test_repair_runs_every_five_minutes_and_reports`. The old test `test_duplicate_webhooks_are_stored_and_processed_once` still passes unchanged.

### Load check (dispatcher, fake provider)

`VKATA_LOAD_TEST=1 pytest -s apps/api/app/tests/test_load_dispatch.py`: 300 queued calls, 4 dispatchers in parallel, concurrency limit 25, CPS 10, calls ended ~0.5 s after dialling:

| Measure | Result |
|---|---|
| Calls dialled | 300 of 300, **each exactly once** |
| Throughput | 9.9 dials/s (the CPS limit is the bottleneck, as intended) |
| Most dials in one second | 10 (limit 10) |
| Most live slots | 12 (limit 25; calls ended quickly) |
| Dispatcher pass time | p50 423 ms, p95 728 ms (201 passes) |
| Most Postgres connections | 7 (test engine is pooled; the worker uses one connection per task) |
| Slots left over at the end | 0 |

### Checked on the real local stack

- Redis was down (corrupted append-only file). It was backed up first, then repaired with `redis-check-aof --fix`: 1,603 bytes cut. The worker reconnected by itself.
- After rebuilding api, worker and beat, one `telephony.repair` + `telephony.reconcile` run found the call stuck in `answered` since 30 Nov. Plivo no longer had a record of it, so it is now `failed` ("provider has no record of the call"), will not be retried, and 0 slots are left.

### Still open before production

1. A real load test: several simultaneous Plivo calls through the voice-engine, with latency, memory per session and failure rate (Phase 10, needs a staging host and vendor credit).
2. H4: tie dialling capacity to voice-engine capacity. M1: count in-flight calls against plan minutes.
3. The outside confirmations in section 7.
