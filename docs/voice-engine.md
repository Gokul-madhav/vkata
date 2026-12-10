# Voice engine design (Pipecat)

Status: Phase 0 draft · 2026-11-25. API names were verified against Pipecat docs on 2026-11-25 (see [decisions/0000](decisions/0000-phase0-verification-log.md)). The exact import paths will be pinned to the Pipecat version chosen in Phase 0.5.

## 1. Responsibilities

- Accept Plivo audio-stream WebSockets (and browser test sessions).
- Run **one Pipecat pipeline per call**. The service is stateless between calls.
- Speak the disclosures, converse, call tools, and end safely.
- Emit transcript segments, per-turn latency, and usage to the api.
- Never read business tables. Everything goes through `/internal/v1` (see api-contract.md).

## 2. Session start

```
WS /ws/plivo
  1. accept()
  2. read first messages until the "start" event → stream_id, call_id (Plivo CallUUID), extra_headers
  3. parse our session token from extra_headers → verify HMAC/JWT (aud=voice, exp ≤ 2 min, call_id, org_id)
     invalid → close; the api reconciler will end the call
  4. GET /internal/v1/calls/{our_call_id}/session-config   (api serves it from a Redis cache keyed by agent_version_id)
  5. build pipeline (below) → run
  6. POST events: stream_started
```

The session token is minted by the api when it renders the Answer URL XML. The audio format (`audio/x-mulaw;rate=8000` or `audio/x-l16;rate=16000`) comes from the agent version and **must match** in both the `<Stream contentType>` and the serializer's `plivo_sample_rate`. Plivo docs state that a mismatch breaks playback.

## 3. Pipeline

```mermaid
flowchart LR
  IN[transport.input<br/>FastAPIWebsocketTransport<br/>+ PlivoFrameSerializer] --> VAD[SileroVADAnalyzer<br/>in transport params]
  VAD --> STT[STT service<br/>streaming]
  STT --> TR1[transcript tap<br/>user segments]
  TR1 --> UAGG[context aggregator<br/>user]
  UAGG --> LLM[LLM service<br/>+ function calling]
  LLM --> TTS[TTS service<br/>streaming]
  TTS --> OUT[transport.output]
  OUT --> AAGG[context aggregator<br/>assistant]
  AAGG --> TR2[transcript tap<br/>agent segments]
  LLM -. tools .-> TOOLS[tools → internal API]
  OBS[[Observers: latency, usage, turn tracking]] -.-> STT & LLM & TTS & OUT
```

Construction:

```python
serializer = PlivoFrameSerializer(
    stream_id=start.stream_id,
    call_id=start.call_id,
    auth_id=settings.plivo_auth_id,
    auth_token=settings.plivo_auth_token,  # enables auto hang-up
    params=PlivoFrameSerializer.InputParams(plivo_sample_rate=cfg.audio.sample_rate),
)
transport = FastAPIWebsocketTransport(
    websocket,
    FastAPIWebsocketParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        add_wav_header=False,
        vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=cfg.vad.stop_secs)),
        serializer=serializer,
    ),
)
stt, llm, tts = providers.build(cfg)  # provider factory
context = LLMContext(messages=[system_prompt(cfg)], tools=tools.schema(cfg))
pipeline = Pipeline([transport.input(), stt, user_agg, llm, tts, transport.output(), assistant_agg])
task = PipelineTask(
    pipeline,
    params=PipelineParams(allow_interruptions=True, enable_metrics=True, enable_usage_metrics=True),
    observers=[LatencyObserver(), UsageObserver()],
)
```

The exact class names (`LLMContext` vs `OpenAILLMContext`, the aggregator factory, the VAD placement) are pinned to the Pipecat version in Phase 0.5. Smart-turn / turn-detection analyzers will be evaluated in the spike.

**Speech preparation:** the TTS service carries a text transform (`voice_engine/speech`,
`SpeechPreparer.tts_transform`) that cleans and normalizes each sentence (numbers, money, dates,
times, abbreviations, pronunciation dictionary) for the voice only. The transcript and the LLM
context keep the LLM's original text. At call time the system prompt also gets the
natural-conversation rules (`CONVERSATION_GUIDE`). Details, rules, settings and rollback:
[speech-preparation.md](speech-preparation.md).

**Streaming delivery:** a custom text aggregator, an `AudioGuard` step before the transport
output and a `SpeechTimingObserver` (`voice_engine/delivery`). Details, settings and rollback:
[speech-delivery.md](speech-delivery.md).

## 4. Provider interfaces

The vendor is chosen by config per agent version. Each interface is a thin factory around Pipecat's own service classes. We do not wrap frames, we only construct and configure the service.

```python
class STTFactory(Protocol):
    name: str

    def supports(self, language: str, sample_rate: int) -> bool: ...
    def create(self, cfg: STTConfig, secrets: Secrets) -> FrameProcessor: ...


class LLMFactory(Protocol):
    def create(self, cfg: LLMConfig, secrets: Secrets) -> LLMService: ...


class TTSFactory(Protocol):
    def voices(self, language: str) -> list[VoiceInfo]: ...
    def create(self, cfg: TTSConfig, secrets: Secrets) -> TTSService: ...
```

Registry: `providers/{stt,llm,tts}/registry.py` maps a `provider` string to a factory. The api's `/catalog/voice-providers` endpoint is generated from the same registry metadata (in shared-schemas), so the UI only offers valid combinations.

Phase 0.5 candidates (to be benchmarked, see risks.md R1):

| Role | Candidate A | Candidate B | Why |
|---|---|---|---|
| STT | **Sarvam** `SarvamSTTService` (WS, te-IN/hi-IN verified) | **Deepgram** (Telugu streaming per vendor, Nova-3 multilingual for code-mix, UNVERIFIED) | Indian-language specialist vs low-latency generalist |
| TTS | **Sarvam Bulbul** `SarvamTTSService` (WS, Telugu, vendor-claimed < 250 ms) | **ElevenLabs Flash/Turbo** or **Cartesia Sonic** (only if Telugu is confirmed) | Indic coverage vs naturalness/latency |
| LLM (realtime) | A fast small model with streaming + tool calling | Sarvam LLM (Pipecat `SarvamLLMService`) for Indic fluency | Latency vs language quality |
| LLM (analysis) | A stronger model with structured JSON output | — | Accuracy, async |

Google Chirp is the fallback STT if both candidates underperform on Telugu.

## 5. Conversation control

| Concern | Design |
|---|---|
| **Disclosure** | The first TTS utterance is the AI-identity line + recording line (from config, on by default), then the greeting. It is queued before the LLM runs and is **not interruptible** (Pipecat uninterruptible frame or interruption suppression during the disclosure). |
| **Barge-in** | `allow_interruptions=True`. VAD start-of-speech during agent audio triggers an interruption, which flushes the TTS and output queues. A minimum-words / min-duration interruption strategy avoids backchannel ("haan", "ok") false barge-ins. Tuned per language in the spike. |
| **Silence** | Idle watchdog: no user speech for `silence_timeout_s` → one re-prompt ("Are you still there?" in the agent language). A second timeout → polite goodbye → `end_call`. |
| **Max duration** | Timer at `max_duration_s - 30` → the LLM is instructed to wrap up. At `max_duration_s` → goodbye → `end_call`. |
| **End-call detection** | The LLM `end_call` tool (with a reason enum), configured end conditions (keywords/intents), opt-out → `record_opt_out` and then `end_call`. The end of a goodbye utterance is awaited before hangup. |
| **Context management** | Keep the system prompt + last N turns verbatim. Older turns are summarised by a cheap LLM call in the background when tokens > threshold. Knowledge comes in through the `retrieve_knowledge` tool only, never the whole knowledge base. |
| **Tools** | `retrieve_knowledge`, `send_information`, `book_slot` (stub → follow-up, labelled), `transfer_to_human` (Plivo method to be verified in Phase 6), `record_opt_out`, `end_call`. Each tool has a timeout (2 s), and on timeout the agent says a filler/fallback phrase. All tools go to the internal API with the per-call token, which makes them tenant-scoped. |
| **Provider failure** | STT/TTS/LLM timeout or error → a pre-synthesised fallback phrase (cached audio per language, so it does not depend on the failing TTS) → retry once / switch to the fallback provider if configured → if still failing, apologise → `end_call(reason=technical)`. Rule: **never leave dead air longer than about 3 s**. |
| **Language** | `languages[]` per agent. The STT language code is fixed or auto-detected where the vendor supports it. Code-mixed te-en/hi-en is handled by vendor multilingual modes (benchmark). TTS voice per language. |

## 6. Metrics (per turn)

`LatencyObserver` records timestamps per turn: `vad_stop`, `stt_final`, `llm_first_token`, `tts_first_byte`, `first_audio_out`, `total = first_audio_out - vad_stop`. It uses Pipecat metrics frames (TTFB, processing) where available, plus our own frame observers. Turns are posted in batches to `/turn-metrics`. In the spike they are written to CSV.

Usage: STT audio seconds, LLM prompt/completion tokens, TTS characters. These go in the final `completed` post and feed `usage_records`.

## 7. Lifecycle and shutdown

- The **session registry** tracks live sessions. `/ready` returns 503 when `draining` or when `active_sessions >= MAX_SESSIONS_PER_TASK`.
- **SIGTERM**: set draining → stop accepting new WS connections (close immediately with a reason, which makes the api reconciler retry the attempt) → wait for live sessions up to `DRAIN_TIMEOUT_S` (default 900 s, aligned with the ALB deregistration delay and ECS `stopTimeout`. ECS caps stopTimeout at 120 s, so long drains rely on scale-in protection, see aws.md) → force goodbye + end_call → exit.
- Capacity per task (CPU-bound by VAD + audio resampling) is to be measured in Phase 0.5/10. Planning assumption: 10–20 concurrent calls per 1 vCPU task (UNVERIFIED).

## 8. Logging and privacy

Structured JSON with `call_id`, `org_id`, `stream_id`, `turn_no`. **No transcript text and no full phone numbers in logs.** Transcripts travel only to the api over the internal API.

## 9. Browser test mode

`/ws/browser-test` uses a Pipecat WebSocket (or SmallWebRTC) transport with the **same pipeline builder** and a test session token from the api. It is used by the agent test console in Phase 6. The Phase 3 test console is text-only.
