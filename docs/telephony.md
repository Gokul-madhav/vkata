# Telephony design

Status: Phase 0 draft · 2026-11-25 · **Built in Phase 5 (2026-11-30)**: see [ADR 0002](decisions/0002-plivo.md) for the verified Plivo facts and the decisions, which win where this draft differs (module paths are `telephony/plivo/*`; the interface is `dial / hangup / get_call / start_recording`; callbacks are `/api/v1/telephony/plivo/{answer,ring,hangup,recording,stream}` with a signed `o/c/s` query; the session token is a 138-character alphanumeric HMAC token, not a JWT; recording uses the Record API). Open questions 1, 2, 4 answered there; 3 and 5 are Phase 6; 6 is still open (risk R3).

## 1. Interface

`apps/api/app/modules/telephony/provider.py`

```python
class TelephonyProvider(Protocol):
    name: str
    async def initiate_call(self, to: str, from_: str, config: CallConfig, idempotency_key: str) -> ProviderCall
    async def end_call(self, provider_call_id: str) -> None
    async def get_call_status(self, provider_call_id: str) -> ProviderCallStatus
    def build_answer_response(self, call: Call, session_token: str) -> Response     # <Stream> XML
    def build_reject_response(self) -> Response                                     # <Hangup/>
    def verify_webhook(self, request: Request, raw_body: bytes) -> bool
    def parse_webhook(self, event_type: str, payload: dict) -> NormalizedCallEvent
    def parse_recording_event(self, payload: dict) -> RecordingEvent
    def limits(self, account: ProviderAccount) -> ProviderLimits                    # cps, concurrency
```

`NormalizedCallEvent { provider, event_type, dedupe_key, provider_call_id, our_call_id?, target_status?, occurred_at, duration_s?, billed_duration_s?, cost?, hangup_cause? }`

Implementations:
- `telephony/plivo/`: **PlivoProvider**, the real one, using the official `plivo` Python SDK (async wrapped in a thread pool if the SDK is sync) or httpx against the REST API.
- `telephony/fake/`: **FakeProvider**, for tests and local only. It is registered only when `APP_ENV in {test, local}` **and** `TELEPHONY_FAKE_ENABLED=true`. It simulates ring/answer/hangup callbacks with configurable outcomes and delays.
- Future: a second India provider (for example Vobiz or Exotel, for number-series coverage) and SIP. The interface has no Plivo-specific types.

Provider selection: `phone_numbers.provider` → provider account → implementation.

## 2. Outbound call (PlivoProvider.initiate_call)

- `answer_url = {PUBLIC_API_URL}/api/v1/telephony/plivo/answer?call_id={our_id}&sig={hmac}`
- `hangup_url`, `ring_url` (with the same signed query), `answer_method=POST`
- `time_limit` = agent max duration + buffer (hard stop at the provider level)
- `ring_timeout` from campaign config (default 30 s)
- Recording: enabled through `<Record>` in the answer XML or the Record API (decided in Phase 5), with the callback to `/telephony/plivo/recording`.
- **Idempotency**: Plivo has no documented idempotency key for Make Call (to verify in Phase 5). We get idempotency on our side: the call row is created with a unique `idempotency_key` and moved to `initiating` **before** the HTTP call. If the worker dies after Plivo accepted but before we saved `request_uuid`, the first callback carries our `call_id`, so the call is never orphaned and is never re-dialled. The dial task only runs when `status = validating`.

## 3. Answer URL

```xml
<Response>
  <Stream bidirectional="true" keepCallAlive="true"
          contentType="audio/x-mulaw;rate=8000"
          extraHeaders="t=<session-token>"
          statusCallbackUrl="{PUBLIC_API_URL}/api/v1/telephony/plivo/stream-status">
    wss://{VOICE_HOST}/ws/plivo
  </Stream>
</Response>
```

- Verify the signature, then `call_id` + `sig`. Load the call. If it is not in `ringing`/`initiating` (for example cancelled), return `<Hangup/>`.
- Transition to `answered` and mint the **session token** (JWT HS256, `aud=voice`, `call_id`, `org_id`, `agent_version_id`, `exp=120s`).
- `extraHeaders` uses a **single key** because the `;` vs `,` separator is UNVERIFIED (the docs contradict each other).
- The response must come within Plivo's answer timeout, so there are no external calls in this path (the DB lookup and a Redis cache warm-up are fine).

## 4. Webhooks

Pipeline for every callback:

1. Read the raw body. `verify_webhook` uses `plivo.utils.validate_v3_signature` (headers `X-Plivo-Signature-V3`, `X-Plivo-Signature-V3-Nonce`) with the **exact public URL** Plivo called. Behind a tunnel or ALB we reconstruct it from `PUBLIC_API_URL`, not from the Host header.
2. `INSERT … ON CONFLICT (provider, dedupe_key) DO NOTHING` into `call_webhook_events` with `signature_valid`. Invalid signatures are stored and flagged, return 403, and are not processed.
3. If the insert happened, enqueue `process_webhook_event(id)`.
4. Return 200.

Processing (worker): `parse_webhook` → find the call by `our_call_id` (query param) or by `(provider, provider_call_id)` → `apply_transition` with `source=provider` → enrich duration/cost/cause → mark `processed_at`. Unknown calls are kept with `process_error='unmatched'` and retried for 10 minutes (to handle a callback arriving before our DB commit).

**Out-of-order** handling follows the ordering rules in call-lifecycle.md. A hangup is authoritative and terminal.

## 5. Reconciliation

Beat runs every 60 s with the `app_system` role:

| Stuck state | Threshold | Action |
|---|---|---|
| validating | > 2 min | Back to queued (dispatcher crashed) |
| initiating | > 2 min | `get_call_status` if a provider id exists, else treat as not dialled → failed(retryable) |
| ringing | > ring_timeout + 60 s | Poll the provider → apply the result |
| answered | > 60 s without stream_started | Poll; if live, `end_call` → failed(engine_unreachable) |
| in_progress | > max_duration + 5 min | Poll; if ended, apply; if live, `end_call` |

Each action writes `call_events` with `source=reconciler`.

## 6. Rate limits

| Limit | Source of truth | Enforcement |
|---|---|---|
| Provider CPS | Plivo account. India region default **2 CPS** (verified 2026-11-25) | Redis token bucket per provider account (`cps:{account}`), Lua atomic take. Plivo 429 → back off and lower the bucket temporarily |
| Provider concurrency | Plivo account. Default **50**. 140/160 series have **separate allocations** (verified) | DB count of active calls per (account, series) |
| Org concurrency | Plan limit | DB count of active calls per org |
| Campaign concurrency | `campaigns.max_concurrent` | DB count per campaign |

The effective budget per dispatch tick is the minimum of all four. The Redis counters are an optimisation only, reconciled against DB counts every minute.

## 7. India-specific constraints (verified)

- **Media anchoring**: both legs must be in India. The Plivo org must be in the India data region (it cannot be changed later). International calling needs a separate Plivo account, which is out of scope for v1.
- **Number series per category**: enforced by the compliance gate, see compliance.md.
- **Domestic routes** require the platform's Plivo account to be KYC-approved as an India-registered business.

## 8. Open questions (Phase 5)

1. Make Call idempotency support and the exact callback parameter names (`CallUUID`, `RequestUUID`, `HangupCause`, `BillDuration`, `TotalCost`).
2. Whether the V3 signature covers POST params. Rely on the SDK helper and add a test with a captured request.
3. `keepCallAlive` semantics when the WS drops, and the transfer-to-human method while a bidirectional stream is active.
4. Recording: `<Record>` vs the Record API alongside `<Stream>`.
5. L16 16 kHz support on the bidirectional stream.
6. Whether **per-tenant Plivo sub-accounts** are needed so each tenant's KYC, DLT, and numbers are separated (see risks.md R3).
