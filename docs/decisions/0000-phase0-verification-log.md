# 0000 — Phase 0 verification log

Status: **Recorded** · Date: 2026-11-25 · Author: Claude (Phase 0)

Every external fact used in the Phase 0 documents is listed here with its source and how well it is confirmed.
Anything not confirmed from an official vendor or regulator page is marked **UNVERIFIED** here and wherever it is used.

Levels:
- **VERIFIED (official docs)**: read on the vendor's or regulator's own documentation on the date above.
- **VENDOR CLAIM**: from the vendor's own marketing or pricing page. Treat as a claim until we measure it in Phase 0.5.
- **UNVERIFIED**: from a third-party source, or contradictory between sources, or not found. Must be confirmed before we rely on it.

---

## 1. Plivo — audio streaming

| Fact | Level | Source |
|---|---|---|
| `<Stream>` XML supports `bidirectional="true"`, `keepCallAlive="true"`, `contentType="audio/x-mulaw;rate=8000"`; the wss URL is the element body | VERIFIED | https://www.plivo.com/docs/voice/xml/audio-streaming.md, https://docs.plivo.com/docs/voice/xml/the-stream-element |
| μ-law 8 kHz is the format Plivo docs present as the recommended option | VERIFIED | same |
| Playback messages sent back over the WS must use the same contentType and sampleRate as the Stream XML, or audio breaks | VERIFIED | https://www.plivo.com/docs/voice-agents/audio-streaming/concepts/audio-streaming-reference.md |
| Start event carries `extra_headers` taken from the Stream XML `extraHeaders` attribute | VERIFIED | same |
| `extraHeaders` separator: docs show both `;` and `,` | **UNVERIFIED (docs contradict)** | audio-streaming guide vs. reference. **Action:** test in Phase 0.5. Until then, pass context as a single signed token (one key=value), so the separator does not matter |
| `audio/x-l16;rate=16000` support | **UNVERIFIED** | Not confirmed in the pages read. **Action:** confirm in Phase 0.5 before benchmarking it |

## 2. Plivo — webhook signatures

| Fact | Level | Source |
|---|---|---|
| Requests to our URLs carry `X-Plivo-Signature-V3`, `X-Plivo-Signature-Ma-V3`, `X-Plivo-Signature-V3-Nonce` | VERIFIED | https://www.plivo.com/docs/voice/concepts/signature-validation.md |
| Algorithm is HMAC-SHA256 with the Auth Token. Python SDK helper: `plivo.utils.validate_v3_signature` | VERIFIED | same, plus https://www.plivo.com/docs/voice/xml/request/validation/ |
| Whether POST params are part of the signed string | **UNVERIFIED (sources contradict)** | **Action:** use the official SDK helper and do not hand-roll the algorithm. Add a test using a request captured in Phase 0.5 |

## 3. Plivo — India rules (read 2026-11-25)

Sources:
- https://www.plivo.com/docs/voice/concepts/india-calling
- https://www.plivo.com/docs/voice/concepts/140-series-provisioning
- https://www.plivo.com/docs/voice/concepts/160-series-provisioning
- https://www.plivo.com/docs/numbers/rent-india-numbers
- https://www.plivo.com/docs/voice/concepts/ucc-management
- https://www.plivo.com/docs/sip-trunking/concepts/account-limits

| Fact | Level |
|---|---|
| "Cold calling is prohibited in India." Commercial calls need explicit digital consent; consent covers only the channel agreed and is revocable at any time | VERIFIED |
| **Consent validity.** Service-call consent for an ongoing purchase or use is valid for **7 days** or until revoked, whichever is earlier, and renewable 7 days at a time. The **6-month** figure is a UCC proof rule: the opt-in date must be within 6 months of the complaint date. Plivo does not state a general expiry for promotional consent | VERIFIED. **Corrects master prompt §5D** |
| A2P is defined as a call initiated by software or an automated platform with no human dialing, and explicitly includes "pre-recorded or artificial (AI-generated) voice" | VERIFIED |
| A separate A2P / AI pre-declaration to the telco | **VERIFIED 2026-11-29** (TRAI gazette text, Third Amendment 2026): AI calls are A2P calls (2(ea)); the sender must declare A2P use and CLI ranges to the originating operator in advance, else UCC (principal reg. 4). See ADR 0007 |
| **140-series**: promotional only. Requires Tata DLT registration, header and template provisioning. Timeline about 5–10 business days | VERIFIED |
| **160-series**: service and transactional, **BFSI only** (RBI / IRDAI / SEBI / PFRDA licence). Timeline about 7–14 business days | VERIFIED |
| **Landline (080, 022, …)**: service and transactional only, promotional strictly prohibited, non-BFSI | VERIFIED |
| Using the wrong series means complaints are treated as UCC regardless of consent | VERIFIED |
| Transactional calls (within 30 minutes of the transaction) and listed service categories do not need explicit consent | VERIFIED |
| Only India-registered businesses can rent Indian numbers and use domestic routes. KYC accepts one of GST certificate, CIN, or Udyam registration; business PAN alone is not accepted | VERIFIED |
| DLT: only Tata Teleservices is supported. The TM must be registered in Mumbai or Karnataka for 140/160. Plivo is the VNO and is neither PE nor TM | VERIFIED |
| Media anchoring: both legs must originate and terminate in India. Violations fail with `violates_media_anchoring`. The data region of a Plivo org cannot be changed after creation, and India plus international calling needs two separate Plivo accounts | VERIFIED |
| UCC complaints: proof due within 5 business days. One unanswered complaint blocks the compliance ID for 15 days. 5 or more complaints in 10 days means 15-day suspension. A second violation means TRAI blacklisting for 1 year. A complainant's number must be removed from calling lists immediately | VERIFIED |
| India data region default limits: **2 outbound CPS, 50 concurrent calls** (Professional plan). 140/160 numbers draw on a separate concurrency allocation | VERIFIED |
| Calling hours (time-of-day window) | **VERIFIED absent 2026-11-29:** the Third Amendment sets no window; customers set time-band preferences the operator scrubs. Platform keeps a configurable 09:00–21:00 default (ADR 0007 #10) |
| DND registry lookup mechanism | **VERIFIED absent for senders 2026-11-29:** the TCCCPR text puts preference scrubbing on the operator (27(1)(a)); no sender lookup. DND check fails closed for promotional calls (ADR 0007 #8) |

## 4. Plivo — pricing

| Fact | Level |
|---|---|
| Outbound to all India networks from Plivo-IN numbers: ₹0.40/min | **UNVERIFIED.** Seen only on `devplivo.plivo.com`. Official page https://www.plivo.com/voice/pricing/in/ not confirmed |
| India number rental: ₹200/month (official) vs ₹250/month (dev page) | **UNVERIFIED (sources contradict)** |
| Billing pulse (per-second vs per-minute) | **UNVERIFIED** |

## 5. Pipecat

| Fact | Level | Source |
|---|---|---|
| `PlivoFrameSerializer(stream_id, call_id=None, auth_id=None, auth_token=None, params=InputParams)`. `InputParams`: `plivo_sample_rate` (default 8000), `sample_rate`, `auto_hang_up` (default True). Handles bidirectional audio, DTMF, and auto termination | VERIFIED | https://reference-server.pipecat.ai/en/stable/api/pipecat.serializers.plivo.html, https://docs.pipecat.ai/server/services/serializers/plivo |
| `FastAPIWebsocketTransport(websocket, params=FastAPIWebsocketParams(serializer=…))`, installed with `pipecat-ai[websocket]` | VERIFIED | https://docs.pipecat.ai/server/services/transport/fastapi-websocket, https://docs.pipecat.ai/pipecat/telephony/plivo-websockets.md |
| Import path `pipecat.transports.websocket.fastapi` vs older `pipecat.transports.network.fastapi_websocket` | **UNVERIFIED** | Pin the version in Phase 0.5 and use whatever that version exports |
| Sarvam services: `pipecat.services.sarvam.{stt,tts,llm}`. `SarvamSTTService` (WS) and `SarvamHttpSTTService`, `SarvamTTSService` (WS) and `SarvamHttpTTSService`. Extra `pipecat-ai[sarvam]` | VERIFIED | https://docs.pipecat.ai/server/services/stt/sarvam, https://docs.pipecat.ai/server/services/tts/sarvam |
| `SarvamRealtimeSTTService` is not in the released package yet (it lives on branch `feat/sarvam-stt-realtime`) | VENDOR CLAIM | https://docs.sarvam.ai/api/integration/pipecat-production-guide. Use the released `SarvamSTTService` |
| Plivo publishes a Pipecat + Sarvam + OpenAI integration guide | VERIFIED (exists) | https://www.plivo.com/docs/voice-agents/audio-streaming/integration-guides/pipecat/sarvam-openai.md |

## 6. STT / TTS candidates

| Fact | Level | Source |
|---|---|---|
| Sarvam streaming STT (WebSocket) supports hi-IN and te-IN, with interim results and VAD tuning | VERIFIED (vendor docs) | https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming |
| Deepgram offers Telugu streaming STT | VENDOR CLAIM | https://deepgram.com/product/speech-to-text/telugu |
| Deepgram Nova-3 multilingual supports Hindi with code-switching | **UNVERIFIED** (third-party) | — |
| Google Chirp is strong on Telugu/Hindi but has higher streaming latency | **UNVERIFIED** (third-party) | — |
| Sarvam Bulbul TTS supports Telugu over WebSocket with "sub-250 ms first byte" | VENDOR CLAIM | https://www.sarvam.ai/apis/text-to-speech/telugu |
| Sarvam Bulbul streaming TTS: about ₹2.00 per 1,000 characters (pay-as-you-go) | VENDOR CLAIM (pricing page) | https://www.sarvam.ai/api-pricing |
| Sarvam STT about ₹0.49/min | **UNVERIFIED** (third-party) | — |
| Deepgram Nova-3: $0.0077/min mono, $0.0092/min multilingual | **UNVERIFIED** (third-party) | — |
| ElevenLabs Flash v2.5: 32 languages, about $0.04 per 1,000 chars. Telugu support | **UNVERIFIED** | — |
| Cartesia Sonic: about $37–39 per 1M chars. Telugu support | **UNVERIFIED** | — |

## 7. Not checked in Phase 0 (deferred)

- LLM vendor pricing and latency for the conversation model and the analysis model. Placeholder numbers in `aws.md` are marked UNVERIFIED.
- AWS ap-south-1 list prices. The figures in `aws.md` are order-of-magnitude estimates and must be recomputed with the AWS Pricing Calculator before Phase 10.
- Razorpay API (Phase 9). Plivo transfer-to-human method (Phase 6).

**Phase 5 update (2026-11-30):** Make Call, callbacks, hangup causes, signature V3 (checked against the SDK), `<Stream>`, stream protocol and status callback, `<Speak>`, Record API and rate limits were re-read; results and remaining gaps are in [ADR 0002](0002-plivo.md).
