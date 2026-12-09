# Call and campaign lifecycle

Status: Phase 0 draft · 2026-11-25

## 1. Call state machine

All transitions are defined in one module (`apps/api/app/modules/calls/state_machine.py`), shared with the worker through `packages/shared-schemas`.

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> validating : dispatcher picks job
  queued --> cancelled : campaign stopped
  validating --> initiating : compliance gate OK + slot acquired
  validating --> blocked_compliance : gate denies
  validating --> queued : no capacity (CPS/concurrency) - requeue
  validating --> cancelled
  initiating --> ringing : provider accepted / ring callback
  initiating --> failed : provider error (non-retryable) / retries exhausted
  initiating --> cancelled
  ringing --> answered : Answer URL hit
  ringing --> no_answer : hangup cause = no answer / timeout
  ringing --> busy : hangup cause = busy
  ringing --> failed : hangup cause = failed / rejected
  ringing --> cancelled : stopped before answer
  answered --> in_progress : voice-engine stream started
  answered --> completed : hangup before stream (short call)
  answered --> failed : stream never opened (timeout)
  in_progress --> completed : hangup
  in_progress --> failed : fatal pipeline error
  completed --> [*]
  no_answer --> [*]
  busy --> [*]
  failed --> [*]
  cancelled --> [*]
  blocked_compliance --> [*]
```

**Terminal states**: `completed, no_answer, busy, failed, cancelled, blocked_compliance`. Once terminal, a call never changes status again. Later events are stored as webhook rows and can enrich data (duration, cost, recording), but they never move the status.

### Rules

1. `apply_transition(call_id, to_status, source, reason, occurred_at)`:
   - `SELECT … FOR UPDATE` the call row.
   - If `to_status == current`, it is a no-op and returns OK (idempotent).
   - If the transition is not in the allowed table, the **ordering rule** below decides.
   - Otherwise it updates `calls.status` and inserts a `call_events` row **in the same transaction**.
2. **Out-of-order handling.** States have a rank: queued 0, validating 1, initiating 2, ringing 3, answered 4, in_progress 5, terminal 9. An event whose target rank is lower than the current rank is recorded and ignored. An event that skips forward is allowed if it is a *provider fact* (for example a hangup arriving before ringing means ringing is implied), so `source=provider` events may jump forward to a terminal state from any non-terminal state. Internal sources must follow the table exactly.
3. **Retry decision** (worker, deterministic code): outcomes `no_answer`, `busy`, and retryable `failed` create a new attempt if `attempts < max_attempts`, the consent is still valid, and the next window slot exists. `next_attempt_at = ended_at + retry_interval` (clamped into the calling window).
4. **Never LLM-driven.** Transitions come only from the dispatcher, provider webhooks, voice-engine lifecycle events, and reconciliation.

### Failure scenarios

| Scenario | Handling |
|---|---|
| Worker crashes after Plivo accepted the call but before saving `provider_call_id` | Idempotency key `call:{cc_id}:{attempt}` is sent to Plivo as a callback URL param. The Answer URL/ring callback carries our `call_id`, so the call is matched on first callback. Reconciliation finds `initiating` calls older than 2 minutes and resolves them by `call_id` lookup |
| Celery redelivers the dial task | The unique `idempotency_key` plus a status check (`must be validating`) makes the second run a no-op |
| Duplicate webhook | Unique `(provider, dedupe_key)`: the insert conflicts and returns 200 immediately |
| Hangup arrives before Answer URL | Provider-fact rule: jump to terminal. The late Answer URL returns `<Hangup/>` |
| Answer URL for a cancelled call | Returns `<Hangup/>` XML |
| Plivo 429 / CPS exceeded | Back off and requeue with `validating → queued`. The attempt is not counted |
| Stuck `ringing` / `in_progress` | Reconciliation (every 1 min) polls `get_call_status` for calls older than a threshold (ringing > 90 s, in_progress > max_duration + 5 min) and applies the provider truth |
| Voice-engine dies mid-call | Plivo ends the stream. `keepCallAlive` behaviour is to be confirmed in Phase 0.5, and the hangup webhook may come late. Reconciliation terminates the call with `end_call` and marks it `failed` with reason `engine_lost` |
| Recording callback missing or download fails | `recordings.status = failed` with retry backoff (5 tries). The call stays `completed`, and the UI shows "recording unavailable" |
| Campaign stopped mid-run | Queued jobs become `cancelled`. Live calls finish naturally. A "stop now" option sends `end_call` to live calls |

## 2. Campaign lifecycle

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> scheduled : schedule (validates)
  draft --> running : start (validates)
  scheduled --> running : beat at start_at
  scheduled --> draft : unschedule
  running --> paused : pause
  paused --> running : resume
  running --> stopping : stop
  paused --> stopping : stop
  stopping --> stopped : no live calls left
  running --> completed : all jobs terminal
  stopped --> [*]
  completed --> [*]
```

**Start** validates the agent version (published), number(s) allowed for the call category, org compliance profile, and window/timezone. In **one transaction** it inserts `campaign_contacts` (`ON CONFLICT DO NOTHING`) plus the first `calls` rows as `queued`, then returns `202`. Per-contact compliance is re-checked at dispatch time, because consent can expire between start and dial.

## 3. Outbound call sequence

```mermaid
sequenceDiagram
  autonumber
  actor M as Manager (React)
  participant API as api (FastAPI)
  participant DB as Postgres
  participant Q as Redis / Celery
  participant W as worker
  participant P as Plivo
  participant C as Callee
  participant VE as voice-engine (Pipecat)
  participant V as STT / LLM / TTS
  participant WS as Live dashboard WS

  M->>API: POST /campaigns/{id}/start
  API->>DB: tx: campaign=running, insert campaign_contacts + calls(queued)
  API-->>M: 202 Accepted
  loop every few seconds (beat)
    W->>DB: SELECT due jobs FOR UPDATE SKIP LOCKED
    W->>W: compliance gate (consent, DND, suppression, window, series, KYC/A2P)
    W->>Q: acquire CPS token + concurrency slot (Redis), DB count as truth
    W->>DB: call queued→validating→initiating (+call_events)
    W->>P: POST Make Call (to, from, answer_url?call_id&sig, hangup_url, ring_url)
    P-->>W: request_uuid
    W->>DB: save provider ids
  end
  P->>C: dial
  P->>API: ring callback (signed)
  API->>DB: persist webhook, dedupe, initiating→ringing
  C-->>P: answers
  P->>API: POST Answer URL (signed)
  API->>DB: ringing→answered
  API-->>P: XML <Stream bidirectional keepCallAlive contentType extraHeaders=token>wss://voice/ws/plivo</Stream>
  P->>VE: WSS connect + start event (streamId, callId, extra_headers)
  VE->>VE: verify session token
  VE->>API: GET /internal/calls/{id}/session-config (cached agent version)
  VE->>API: POST /internal/calls/{id}/events (stream_started)
  API->>DB: answered→in_progress
  VE-->>C: disclosure (AI identity + recording) + greeting via TTS
  loop each turn
    C->>P: speech
    P->>VE: audio frames
    VE->>V: VAD → STT stream → LLM (+tools) → TTS stream
    V-->>VE: audio
    VE-->>P: audio frames (barge-in clears queue)
    VE->>API: batched transcript segments + turn metrics
  end
  VE->>P: end_call (or caller hangs up)
  VE->>API: POST call.completed (final transcript, usage)
  P->>API: hangup callback (duration, cause, cost)
  API->>DB: in_progress→completed
  P->>API: recording callback
  API->>Q: enqueue download_recording, analyse_call
  W->>P: fetch recording → S3
  W->>V: analysis LLM (structured JSON)
  W->>DB: call_analytics, followup_tasks, usage_records
  API-->>WS: publish org channel events (status changes, counts)
  WS-->>M: live campaign view updates
```

## 4. Dispatcher algorithm (Phase 4)

```
every DISPATCH_TICK (2 s):
  for each running campaign (round-robin by priority):
    budget = min(org_concurrency_free, campaign_concurrency_free, provider_concurrency_free)
    if budget == 0: continue
    jobs = SELECT … FROM campaign_contacts
           WHERE campaign_id=? AND status='pending' AND next_attempt_at <= now()
           ORDER BY next_attempt_at LIMIT budget FOR UPDATE SKIP LOCKED
    for job in jobs:
      gate = compliance.is_callable(contact, campaign, number, now)
      if not gate.allowed: mark blocked_compliance (reasons), continue
      if not cps_bucket.try_take(provider_account): requeue, break
      create call row (unique active-call index guarantees single active call)
      enqueue telephony.dial(call_id)
```

Concurrency is counted from `calls` in active states (DB = truth). A Redis counter is a fast pre-check, reconciled every minute. CPS uses a Redis token bucket per provider account. The default comes from the Plivo India limit (2 CPS, 50 concurrent, verified 2026-11-25) and is configurable.
