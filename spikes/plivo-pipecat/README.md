# Phase 0.5 spike — Plivo + Pipecat voice benchmark

**Throwaway code.** It exists to measure latency and quality and choose STT/TTS/LLM
vendors. Nothing in `apps/` may import it. Pinned: `pipecat-ai==1.17.0`.

```
Plivo call ──► POST /answer ──► <Stream bidirectional> XML
Plivo audio ◄─► WS /ws ──► Pipecat: input → STT → user agg (Silero VAD) → LLM(+end_call) → TTS → output
Plivo hangup ──► POST /hangup ──► results/hangups.jsonl (duration, billed duration, cost)
Every turn ──► results/turns.csv (latency breakdown)   Every call ──► results/transcripts/<id>.json
```

## Why Docker

On this Windows machine, **Smart App Control blocked a native DLL** that Pipecat imports
(`loudness`). The spike therefore runs in a Linux container. Docker Desktop must be running.

## Setup (once)

1. `cp .env.example .env` and fill it in (already done on this machine; only
   `PLIVO_FROM_NUMBER` is missing).
2. Start the public tunnel in its own terminal:
   ```
   ngrok http 7860
   ```
   Copy the `https://xxxx.ngrok-free.app` host (**without** `https://`) into `PUBLIC_HOST` in `.env`.
   A free ngrok URL changes every restart, so update `PUBLIC_HOST` each time.
3. Start the server:
   ```
   docker compose up --build -d
   docker compose logs -f spike
   ```
   Check: `curl http://localhost:7860/health` → `{"status":"ok"}`.

If you change `.env`, run `docker compose up -d` again so the container picks up the change.

## Make a test call

Only numbers in `TEST_TO_NUMBER` can be dialled.

```
docker compose exec spike python scripts/call.py                       # .env defaults
docker compose exec spike python scripts/call.py --lang hi
docker compose exec spike python scripts/call.py --lang te --tts cartesia
docker compose exec spike python scripts/call.py --lang te-en --fmt l16_16k
```

What you should hear: the fixed AI and recording disclosure, then three questions (name,
city, voice naturalness 1–10), then a goodbye and hang-up. Try these during calls:
- **Barge-in:** talk over the agent. It should stop within about 0.5 s.
- **Silence:** say nothing. You should get one re-prompt after 8 s, then a goodbye.
- **Opt-out:** say "don't call me again". It should apologise and hang up.

## Talk to it from the browser (web call)

```
docker compose exec spike python scripts/web_link.py     # prints http://localhost:7860/web?k=...
```
Open that link in Chrome or Edge. Pick the language, model, voice and turn detection, then
press **Start call** and allow the microphone. The page shows the live conversation and the
latency of each reply. Audio is 16 kHz PCM over a WebSocket (`/web/ws`), into the same
pipeline as a Plivo call. Without headphones, tick nothing: your mic is muted while the agent
speaks, so it doesn't hear itself. With headphones, tick the box to be able to interrupt.
Web calls are saved like phone calls (transcripts, `turns.csv`, combo `...|web16k|...`).

**Recordings:** the server records every call (web, synthetic and Plivo) as a stereo WAV,
`results/audio/calls/<call_id>.wav` (**left = caller, right = agent**). When a web call ends,
the page shows a player and a download link for it.

## Test without a phone (synthetic caller)

`scripts/fake_plivo.py` connects to `/ws` exactly as Plivo does and plays a caller whose
answers are synthesised with Sarvam TTS. No Plivo number or ngrok is needed.

```
docker compose exec spike python scripts/fake_plivo.py --mode converse --lang te
docker compose exec spike python scripts/fake_plivo.py --mode converse --lang en --turn smart
docker compose exec spike python scripts/fake_plivo.py --mode silence          # re-prompt + goodbye
```

Every run saves a **stereo WAV** to `results/audio/` (**left = caller, right = AI agent**), laid
out on the real timeline, so you hear the gaps exactly as a caller would. Open it in any
player (Windows Media Player, VLC, Audacity).

Synthetic speech is cleaner than a real caller on a phone line, so STT accuracy here is
optimistic, and latency excludes the Plivo ↔ handset network leg. Use it to debug and to
compare options. Real calls remain the source of truth.

## Benchmark matrix

For each combination, make **at least 3 calls** (about 9+ turns):

| Axis | Values |
|---|---|
| STT | sarvam, deepgram (needs `DEEPGRAM_API_KEY`) |
| TTS | sarvam (bulbul:v4-flash, female voice per language), cartesia (needs `CARTESIA_VOICE_ID`), elevenlabs (optional) |
| Audio | mulaw8k, l16_16k |
| Language | en, hi, te, te-en |
| LLM | anthropic (default, `LLM_MODEL=claude-haiku-5-5`), sarvam, openai (optional) |
| Turn detection | timeout (default: fixed 0.4 s pause), smart (Pipecat smart-turn model) |

Then:
```
docker compose exec spike python scripts/summarize.py --out results/summary.md
```
After each call, note quality (STT errors, voice naturalness 1–5, barge-in yes/no) in
`results/notes.md`. Transcripts in `results/transcripts/` help with this.

## What "latency" means here

`total_ms` runs from the moment the caller stopped speaking to our server sending the first
agent audio. It comes from Pipecat's `UserBotLatencyObserver`. It **excludes** the network
leg Plivo → handset (not observable server-side), so add about 100–200 ms for perceived latency
(UNVERIFIED, to be checked by ear and with call recordings). The breakdown columns
`vad_stop_ms`, `stt_final_ms`, `llm_first_token_ms`, `agg_ms`, and `tts_first_byte_ms` sum to the total.

## Known gaps

- **L16 16 kHz**: Pipecat's `PlivoFrameSerializer` hard-codes μ-law. `spike/serializers.py`
  adds an L16 variant. Plivo's L16 byte order is undocumented: if audio is static, set
  `L16_BIG_ENDIAN=true`.
- Deepgram/Cartesia Indic language codes are UNVERIFIED (this spike tests them).
- `/answer` and `/ws` are protected by `SPIKE_SECRET`, not Plivo signature validation
  (production design in `docs/telephony.md`).
- Recording is not enabled in the spike.

## Dev checks

```
docker compose run --rm spike sh -c "uv sync --frozen && ruff check . && mypy spike scripts"
```
