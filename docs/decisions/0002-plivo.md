# ADR 0002: Telephony with Plivo (Phase 5)

Status: accepted for Phase 5, 2026-11-30. Owner sign-off pending (phase approval).

Scope: real outbound calls through Plivo with a durable call state machine, signed webhooks, reconciliation and recordings. The voice-engine only validates the stream and plays a chime until the Pipecat pipeline arrives in Phase 6.

## What was verified (official sources, read 2026-11-30)

Sources: plivo.com/docs (voice/api/calls; voice/concepts/callbacks, signature-validation, account-limits, callback-configurations; voice/troubleshooting/hangup-causes; voice/xml/overview, record, audio-output; voice-agents/audio-streaming/xml/stream and concepts/audio-streaming-reference; voice/api/recordings) and the official SDK source `plivo/utils/signature_v3.py` (github.com/plivo/plivo-python).

| Fact | Level |
|---|---|
| Make a call: `POST /v1/Account/{auth_id}/Call/`, Basic auth. Params used: `from`, `to`, `answer_url`/`answer_method`, `ring_url`/`ring_method`, `hangup_url`/`hangup_method`, `time_limit` (default 14400 s), `ring_timeout`. Response `{"message": "call fired", "request_uuid", "api_id"}` | VERIFIED (HTTP status of success not stated; we accept 200/201/202) |
| **No idempotency key** for Make Call | VERIFIED (not stated anywhere) |
| Errors: 429 = API rate limit (300 requests / 5 s, separate bucket for call-initiating APIs; blocked, not queued); 403 `Concurrency Limit Breached` (also per 140/160 series); 400 = India number rules | VERIFIED |
| India Professional defaults: **2 CPS, 50 concurrent**; above CPS the API queues, above concurrency it rejects | VERIFIED |
| ring_url: `CallUUID`, `RequestUUID`, `CallStatus=ringing`, `Event=Ring` (may fire more than once). answer_url: `CallUUID`, `RequestUUID`, `CallStatus=in-progress`, `Event=StartApp`. hangup_url: `CallUUID`, `RequestUUID`, `CallStatus`, `StartTime`, `AnswerTime`, `EndTime` | VERIFIED |
| `HangupCause`, `Duration`, `BillDuration`, `TotalCost` are listed in the XML overview's completed-call parameters, **not** in the hangup_url table | PARTLY: parser tolerates their absence. Confirm on the first real call |
| Raw causes `NORMAL_CLEARING`, `USER_BUSY`, `NO_ANSWER`, `CALL_REJECTED`, `UNALLOCATED_NUMBER`, `NETWORK_OUT_OF_ORDER`; named causes (`No Answer`, `Ring Timeout Reached`, `Busy Line`, `Rejected`, `Error Reaching Answer URL`, …); CallStatus `completed`, `busy`, `failed`, `timeout`, `no-answer` | VERIFIED |
| Signature V3: headers `X-Plivo-Signature-V3`, `X-Plivo-Signature-Ma-V3`, `X-Plivo-Signature-V3-Nonce`; HMAC-SHA256 of (URL with sorted query, `.`, sorted POST params as name+value) + `.` + nonce, Base64; comma-separated list when tokens rotate | VERIFIED; **our port matches the SDK on 5 cases** (run in a throw-away container, SDK not added as a dependency) |
| Retries: default 1 retry on connect/read timeout (`rc`, `rp` URL-fragment options); callbacks page says "if a 200 is not returned" | VERIFIED (the two pages differ; we return 200 fast and dedupe) |
| `<Stream>`: body is the wss URL; `bidirectional`, `keepCallAlive`, `contentType` (`audio/x-mulaw;rate=8000` …), `streamTimeout` (default 86400), `extraHeaders` (max 512 bytes, `[A-Za-z0-9]` only), `statusCallbackUrl`/`Method`. With `keepCallAlive` the stream runs exclusively; XML after it runs when the stream ends | VERIFIED |
| Stream protocol: `start` event with `start.callId`, `start.streamId`, `start.mediaFormat`, top-level `extra_headers` (example uses `;`, XML page uses `,`); we send `playAudio` with `media.contentType/sampleRate/payload` | VERIFIED |
| Stream status callback: `Event` ∈ {`started`, `stopped`, `failed`}, `CallUUID`, `StreamID`, `Timestamp`, `StatusReason` | VERIFIED |
| `<Speak>`: `voice` WOMAN/MAN, `language` from a list **without en-IN/hi-IN** | VERIFIED (so en-US is used for the interim disclosures) |
| Record API: `POST …/Call/{uuid}/Record/` `{time_limit, file_format, callback_url, callback_method}` → `{"url", "recording_id"}`; callback params are **snake_case** (`record_url`, `recording_id`, `recording_duration`, `call_uuid`); `<Record>` XML callbacks are CamelCase | VERIFIED |
| **Correction from a real call (2026-12-02):** the Record API's reply had **no** `recording_id` (200 with `api_id`/`message`), and the recording callback sends the snake_case fields **inside one form field `response` holding a JSON string**. The parser unwraps it; a reply without an id is fine because the callback creates the row. Plivo's hangup `TotalCost` is in **USD** on this account (150 billed s → 0.01188 ≈ $0.00475/min; list price ₹0.38/min, 30 s pulses) | VERIFIED on a real call |
| Recording URLs are public by default; "HTTP Auth on recordings" makes them need Basic auth | VERIFIED |
| Live call `GET …/Call/{uuid}/?status=live`; CDR `GET …/Call/{uuid}/` (`hangup_cause_name`, `bill_duration`, `total_amount`, `answer_time`, `hangup_source`); hang up `DELETE …/Call/{uuid}/` → 204 (also cancels a queued call) | VERIFIED; **404 behaviour not stated**: we read 404 as "not found here" |
| Currency of `TotalCost` / `total_amount` | **NOT STATED**: stored as a number, `cost_currency` left empty |
| `<Hangup/>` XML element | From the XML element list (overview); not re-read in detail |
| Plivo transfer-to-human while a bidirectional stream runs | Not read (Phase 6) |

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | `PlivoProvider` talks to the REST API with **httpx** (async), not the synchronous SDK. Interface: `dial`, `hangup`, `get_call`, `start_recording`; Answer XML and callback parsing live in `telephony/plivo/`. | No thread pool in the dispatcher; the interface stays provider-neutral. |
| 2 | V3 signatures are checked with our own port of the SDK algorithm (constant-time compare), against the URL rebuilt from `PUBLIC_API_URL` (not the Host header). | Works behind tunnels and load balancers; no SDK dependency. |
| 3 | Every callback URL carries our own `o`/`c`/`s` query (HMAC of org + call with a key derived from `INTERNAL_SERVICE_SECRET`). A request without it is refused and only logged; with it but a bad Plivo signature, it is **stored** with `signature_valid=false` under a random dedupe key, refused (403) and never processed. | Tenant known before any DB read (RLS); a forged request can't take the real event's dedupe key. |
| 4 | Voice session token: org hex + call hex + expiry + HMAC hex (138 alphanumeric chars, 120 s) in `extraHeaders="t=…"`; the voice-engine presents it to `POST /internal/v1/voice-sessions`, which moves the call to `in_progress`. | extraHeaders only allows `[A-Za-z0-9]`, so no JWT; the api stays the only verifier. |
| 5 | Webhooks: raw form stored in `call_webhook_events`, unique `(provider, dedupe_key)` with keys from Plivo's guidance (`hangup:{CallUUID}`, `recording:{RecordingID}`, `stream:{StreamID}:{Event}`, hash fallback); processing enqueued (`telephony.process_webhook`), 200 returned at once. All state changes go through `apply_transition`; terminal states are final; late events are kept as `ignored`. Billing and cause are still copied onto an ended call. | Retries, duplicates and out-of-order delivery are normal. |
| 6 | Answer URL handled inline: one row lock, no external calls. Live call → `answered` + `<Speak>` (AI-identity and recording disclosures, en-US) + `<Stream bidirectional keepCallAlive>`; any other state → `<Hangup/>`. | Plivo waits for the XML; a cancelled or ended call must never be connected. |
| 7 | Hangup mapping: answered (AnswerTime or BillDuration) → `completed` (or `failed` for answer-URL/XML errors); else no-answer/timeout causes → `no_answer`; busy → `busy`; anything else → `failed`. If we saw the answer ourselves, a "no answer" hangup still counts as `completed`. | One table, unit-tested; uses names and raw causes. |
| 8 | **No second dial, ever, for one call row.** The call is `initiating` (committed) before the HTTP request. Connect errors are retryable (a new attempt row, per campaign policy); a timeout **after** sending or a 5xx is *ambiguous*: the call stays `initiating` and waits for callbacks or the reconciler. | Plivo has no idempotency key; a duplicate dial rings a person twice. |
| 9 | Reconciliation (beat, 60 s) walks `call_slots` (global, ids only) per org: ended → real outcome; live → extend the slot lease, hang up an answered call with no stream after 90 s (`failed`, not retried) or one far past its time limit; no callback and no provider id after 15 min, or "unknown" to the provider → `failed` with `no_retry`. | Lost calls are settled without ever risking a double ring. |
| 10 | Provider per deployment (`TELEPHONY_PROVIDER=plivo|fake`); `calls.provider` is stored per call. **`DIAL_ALLOWLIST`** wraps every provider: outside staging/production a real provider refuses all dials while it is empty. | A local mistake can only ring the developer's own phone. |
| 11 | Recording: Plivo Record API started by a worker task once the call is answered, only when the agent has a recording disclosure **and** it is spoken (Phase 5: `<Speak>`). Callback → row `pending` → `telephony.fetch_recording` copies to `recordings/{org}/{call}/{rec}.mp3` with backoff (30 s … 10 min, 5 tries) → `stored` or `failed`. Downloads only from `*.plivo.com`/`*.amazonaws.com` over HTTPS, redirects re-checked, Plivo credentials sent **only** to plivo.com, 200 MB cap. Playback through 5-minute presigned links (manager+), audited. | Recording without disclosure is not allowed; the URL arrives in a callback, so SSRF and credential leaks are guarded. |
| 12 | `POST /api/v1/calls/test` (manager): a one-off call from the agent's published version to a number in `DIAL_ALLOWLIST`, through the same gate (org KYC/A2P/DLT, number series, calling window), CPS meter, slot and state machine. No campaign, never retried. | "Call my verified test number" (master prompt 5B) and the Phase 5 manual test. |
| 13 | DPDP erasure now also marks the contact's recordings `deleted` (the files are removed by `telephony.purge_recordings`) and strips `From`/`To` from stored callbacks. | Personal data in the new tables. |
| 14 | Interim voice-engine (Phase 5): read `start`, open the voice session, play a 0.5 s chime (μ-law 8 kHz), hold 3 s, close. With nothing after `<Stream>`, Plivo ends the call. | The real pipeline is Phase 6; the path is exercised end to end now. |
| 15 | Cost: `billed_duration_s` and `cost_amount` from the hangup callback (or the CDR via reconciliation); currency left empty until confirmed. | Fields the provider gives; no guessed currency. |

## Verified on this machine

- pytest **458 passed** (60 new): signature construction and tampering, hangup mapping table, signed URLs and tokens, Answer XML, Plivo client with mocked HTTP (dial body and callbacks, 429/403/400/5xx/timeout classification, live/ended/unknown lookups, hang up, record), allow-list; against Postgres: full webhook call, bad signature stored and refused, forged callback URL, duplicates processed once, hangup-before-ring/answer, unanswered retry, answer for a cancelled call, voice session token checks, recording copy (retry → stored → skipped, give-up, foreign host, credentials only to plivo.com), erasure, reconciliation (settle, extend, hang up, lost without retry), **worker crash mid-dial never dials twice**, ambiguous dial, test call allow-list and gate.
- Live run on the local stack (in-process api + **real** worker, beat, voice-engine container, api container, MinIO): allow-list refusal; test call refused at 21:52 IST for `outside_calling_window`; ring processed by the worker; forged signature 403; Answer XML; the voice-engine validated the token with the api, played the chime and closed (1000); call `in_progress`; hangup twice → one row, `completed` with billed 60 s and cost; worker started the recording on answer; the recording callback made it `pending`; worker copy attempts retried with backoff (no route to Plivo media here); copy with a mocked download stored it in MinIO; call detail showed `validating → initiating → ringing → answered → in_progress → completed`.
- **Not done:** a real PSTN call. It needs `PLIVO_AUTH_ID`/`PLIVO_AUTH_TOKEN` (rotated) and `PLIVO_FROM_NUMBER` in `.env`, a tunnel, and your phone in `DIAL_ALLOWLIST` (runbook: `docs/runbooks/plivo-test-call.md`).

## Real PSTN calls (2026-12-02)

From `+918031990069` (Plivo Bengaluru landline, India compliance application accepted) to the developer's mobile, through ngrok:
- **Unanswered:** `ring` (signed) → `hangup` `Ring Timeout Reached` after ~29 s → `no_answer`, billed 0.
- **Answered, conversation (Phase 6):** 167 s, `ring`, `answer`, `StartStream`, `hangup` all with **valid V3 signatures**; history `queued → validating → initiating → ringing → answered → in_progress (voice stream connected) → completed`; billed 180 s, cost 0.01425 at rate 0.00475/min.
- **Found and fixed:** in the stream `start` event Plivo sends the `<Stream extraHeaders>` as `{X-PH-t=TOKEN}` (the `X-PH-` prefix plus braces), not `t=TOKEN`. The voice-engine found no token and closed the stream, so the call ended one second after answer (3 calls). `plivo_stream.parse_extra_headers` now accepts every form seen; a missing token logs the message shape (never the value).
- **Recording not exercised on a real call:** the agent used (Kavya v2) has no recording-disclosure line, so by design (owner's decision 2026-12-01) its calls are not recorded. Recording start → callback → copy to MinIO remains verified only with signed simulated callbacks (above).

## Open questions and risks

| # | Item |
|---|---|
| P1 | **Closed 2026-12-02 (real calls).** The hangup callback carries `HangupCause`, `HangupCauseName`, `HangupCauseCode`, `HangupSource`, `Duration`, `BillDuration`, `BillRate`, `TotalCost`, `AnswerTime`, `StartTime`, `EndTime`, `ComplianceStatus` (`accepted`); the parser needed no change. Billing is in **30-second pulses** (1 s → 30 billed; 167 s → 180). **No currency field anywhere** in the callbacks: `cost_currency` stays empty, and the account currency must come from the Plivo console/invoice. When the voice-engine ends a call by closing the stream, Plivo reports `End Of XML Instructions` (code 4010), mapped to `completed`. |
| P2 | 404 behaviour of the live-call and CDR GETs is not documented. A live call that returns 404 on `?status=live` and is not yet in the CDR reads as "unknown" and is only failed after 15 min. |
| P3 | Plivo's default answer-URL retry (1, on timeout) can request the Answer URL twice; handled (same XML, deduped row), but a slow api could still exceed Plivo's timeout: the Answer path does one row lock and no external calls. |
| P4 | Interim `<Speak>` uses an en-US voice for the disclosures; Hindi/Telugu disclosure lines would sound wrong. Phase 6 moves the disclosures into the pipeline. |
| P5 | Per-tenant Plivo sub-accounts (risk R3) are still not used: one account, one CPS/concurrency pool for all orgs. |
| P6 | Slot leases expire after 30 min; the reconciler renews live calls every minute, but if beat is down for 30 min a long live call's slot is reclaimed and capacity briefly overcounts. |
