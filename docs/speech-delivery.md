# Streaming speech delivery (voice-engine)

How the agent's reply gets from Claude to the caller's ear, and the settings that control it.
Code: `apps/voice-engine/voice_engine/delivery/` and `conversation/providers.py` (`build_tts`).
Tests: `voice_engine/tests/test_delivery.py`. Speech preparation (numbers, money, dictionary)
is a separate layer: [speech-preparation.md](speech-preparation.md).

## 1. The pipeline

```
Claude (streams tokens)
  -> text aggregation     delivery/aggregation.py   cut into sentences (or phrases)
  -> speech preparation   speech/                   voice-only text clean-up
  -> Sarvam TTS           Pipecat SarvamTTSService  WebSocket, bulbul:v4-flash
  -> AudioGuard           delivery/audio_guard.py   stale / invalid / too much audio
  -> transport output     Pipecat                   paces audio in real time
  -> Plivo                PlivoFrameSerializer      playAudio, mu-law 8 kHz
```

What already existed before this work and is kept as is: Claude streaming through Pipecat,
Sarvam's **official WebSocket streaming TTS** (Pipecat `SarvamTTSService`, `wss://api.sarvam.ai/
text-to-speech/ws`), barge-in through Silero VAD and Pipecat interruptions, the Plivo protocol.

## 2. Text aggregation

Pipecat's own sentence detector (`SimpleTextAggregator`, sentencex + lookahead) is kept and
extended by `DeliveryTextAggregator`:

| Mode (`TTS_AGGREGATION_MODE`) | Cuts the text… |
|---|---|
| `sentence` | at sentence ends (`. ! ? ।` …), plus a size cap at a word boundary |
| `first_phrase` (default) | like `phrase` for the first piece of each reply, so the caller hears the agent sooner; then whole sentences |
| `phrase` | also after `, ; :` or a dash once `TTS_MIN_CHUNK_SIZE` characters are buffered, and when text has waited `TTS_MAX_AGGREGATION_WAIT_MS` (at the next word boundary) |
| `token` | not at all: every LLM token goes straight to Sarvam (Pipecat's token mode) |

Rules in every mode: a cut happens only once a whole word has arrived (never inside a word or
number); punctuation stays with its piece; nothing is lost, duplicated or reordered; the tail of
a reply is sent when Claude finishes (Pipecat flushes it); an interruption empties the buffer.
`sentence` never cuts mid-sentence by time because Sarvam synthesises each buffer on its own and
half a sentence spoken alone sounds unnatural.

## 3. Sarvam TTS integration (verified against the docs, 2026-12-09)

- Pipecat sends each piece as a `text` message and a `flush` at the end of the reply. Sarvam
  waits for `min_buffer_size` characters (or a flush) before it speaks. Pipecat's default of 50
  held short first sentences ("Hello Ravi!") back until the next sentence arrived; it is now
  `TTS_MIN_CHUNK_SIZE` (default **30**, Sarvam's minimum; range 30-200).
- `max_chunk_length` = `TTS_MAX_CHUNK_SIZE` (default 150, Sarvam range 50-500).
- Each piece now ends with a space (`append_trailing_space`): before, Sarvam's buffer saw
  "Hello!How are you?" with no space between sentences.
- We do **not** flush after every sentence: Sarvam sends a `final` event per flush and Pipecat
  1.17 closes the reply on the first one, which would cut the rest of the reply.
- Sarvam has **no server-side cancel**. On barge-in Pipecat (`InterruptibleTTSService`) drops the
  reply's audio and reconnects the socket, which is what Sarvam's docs recommend.
- Idle sockets close after 60 s; Pipecat sends `ping` keepalives. Rate limits reject the
  connection with HTTP 429; a failed send reports an error and reconnects for the next reply.
- `TTS_STREAMING_ENABLED=false` uses Sarvam's HTTP API instead (one request per piece, own
  HTTP session per call, closed at the end). Slower first audio; it is the rollback path.

## 4. Audio format

| Hop | Format |
|---|---|
| Sarvam -> voice-engine | `linear16` PCM, mono, at the line rate (8000 Hz on Plivo) |
| inside Pipecat | 16-bit PCM 8 kHz; no resampling because TTS rate = line rate |
| voice-engine -> Plivo | `playAudio`, base64 G.711 mu-law (`audio/x-mulaw`), 8000 Hz, converted once |
| barge-in | Plivo gets `clearAudio`, so audio it already buffered is dropped too |

Chunk size follows Sarvam's messages; the transport output paces them in real time.

## 5. Buffering and interruption

- Per call, never shared: each call has its own pipeline, TTS socket, aggregator and AudioGuard.
- Backpressure: Pipecat pauses the TTS's input while a reply is being spoken
  (`pause_frame_processing`), and Claude's replies are capped at 400 tokens.
- AudioGuard (last step before the line): drops interruptible audio of a reply that was cut off
  (uninterruptible speech such as disclosures and goodbyes is never dropped), drops empty or
  non-mono frames, carries a stray odd byte to the next frame so samples stay aligned, and caps one
  reply at `TTS_AUDIO_BUFFER_LIMIT` seconds of audio (default 60). Counts appear in the
  `session finished` log (`audio_dropped_stale`, `audio_dropped_invalid`, `audio_dropped_over_limit`).
- Barge-in: Silero VAD -> Pipecat interruption -> the TTS drops the reply and reconnects, the
  transport clears its queue, Plivo gets `clearAudio`, the AudioGuard drops any late chunk.
  `TTS_BARGE_IN_ENABLED=false` keeps the agent talking to the end (the caller's words still
  start a turn afterwards).
- Disclosures stay uninterruptible and the caller stays muted until they finish (unchanged).

## 6. Timing (latency instrumentation)

`SpeechTimingObserver` measures every caller turn from the moment the caller stopped talking,
using the pipeline clock, and logs p50 / p95 / p99 per stage in the `session finished` line:

`llm_first_token`, `first_phrase`, `tts_request`, `tts_first_audio`, `first_audio_sent`,
`first_audible` (the transport started playing), `response_complete`, and for barge-in
`interrupt_detect` and `interrupt_stop` (caller started talking -> agent audio stopped).
Fields look like `first_audible_p95_ms`. The greeting isn't a caller turn; the existing per-turn
latency (`turn_metrics`, p50/p95 in the call result) still covers every turn.

`first_audible` is when the voice-engine starts sending audio; the phone network adds its own
delay (~100-300 ms) that can't be seen from here.

## 7. Latency results

| | p50 first audible | p95 first audible | Source |
|---|---|---|---|
| Before (Phase 6, real calls) | 1.74 s | not recorded | progress.md, measured 2026-12-02 |
| After this change | **not measured yet** | **not measured yet** | needs real calls |

Targets: p50 < 1.2 s, p95 < 2 s. No improvement is claimed until it is measured. To measure:
make 10+ real test calls with default settings, read the `first_audible_p50_ms` /
`first_audible_p95_ms` / `first_audible_p99_ms` fields of each `session finished` log, then
repeat with `TTS_MIN_CHUNK_SIZE=50` (the old Sarvam buffer) to compare.

## 8. Settings

| Key | Default | What it does |
|---|---|---|
| `TTS_STREAMING_ENABLED` | `true` | Sarvam WebSocket streaming. `false` = Sarvam HTTP API |
| `TTS_AGGREGATION_MODE` | `first_phrase` | `first_phrase`, `sentence`, `phrase` or `token` (section 2) |
| `TTS_MIN_CHUNK_SIZE` | `30` | Sarvam `min_buffer_size` (30-200) and the shortest phrase |
| `TTS_MAX_CHUNK_SIZE` | `150` | Sarvam `max_chunk_length` (50-500) and the longest piece |
| `TTS_MAX_AGGREGATION_WAIT_MS` | `0` | `phrase` and `first_phrase` mode: send waiting text after this long (0 = off) |
| `TTS_STOP_TIMEOUT_S` | `8` | how long Sarvam may go quiet mid-reply before the reply counts as done (Pipecat default 3 s ended long replies early) |
| `TTS_AUDIO_BUFFER_LIMIT` | `60` | Most seconds of audio one reply may hold |
| `TTS_TRIM_START_SILENCE` | `true` | Skips the 0.1-0.2 s of silence Sarvam puts before the first word of a reply, so the caller waits less. 0.02 s is kept. |
| `TTS_SENTENCE_PAUSE_MS` | `200` | Extra silence between two sentences of a reply (0 = off). Added by the AudioGuard where Bulbul v4 flash starts a new piece of text (it opens each with digital silence), never inside a word |
| `TTS_BARGE_IN_ENABLED` | `true` | The caller can interrupt the agent |
| `LINE_FREEZE_S` | `1.0` | No audio from the caller for this long is logged as `line froze`. The `session finished` log line has `line_freezes`, `line_gap_max_ms` and `program_stall_max_ms` (a big stall = our program was stuck; a small one = the network) |

Existing agents need no change: the defaults keep sentence-based delivery and barge-in.

## 9. Rollback

From the most to the least targeted, each in `.env` then restart the voice-engine:

1. Old Sarvam buffer: `TTS_MIN_CHUNK_SIZE=50`.
2. Old aggregation: `TTS_AGGREGATION_MODE=sentence` (never cuts at commas).
3. Sarvam HTTP instead of streaming: `TTS_STREAMING_ENABLED=false`.
4. Full code rollback: revert the commit that added `voice_engine/delivery/` (no database or
   api change to undo).

## 10. Known limits

- Real-call latency is not measured yet (section 7). The tests use mocks for Claude, Sarvam
  and Plivo.
- Sarvam can't cancel synthesis server-side; barge-in relies on dropping audio and reconnecting.
- Sarvam's buffer still holds a reply shorter than `TTS_MIN_CHUNK_SIZE` until Claude finishes it.
- `DeliveryTextAggregator` replaces Pipecat's private `_text_aggregator` and uses the
  lookahead state of `SimpleTextAggregator`; re-check both when upgrading Pipecat (pinned 1.17.0).
