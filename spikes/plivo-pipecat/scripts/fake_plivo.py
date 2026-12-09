"""Fake Plivo audio-stream client: smoke test + synthetic-caller benchmark, no phone needed.

Connects to /ws exactly like Plivo (start event, then 20 ms media frames) and either:
  --mode silence   streams silence: checks disclosure, silence re-prompt, goodbye, hang-up
  --mode converse  plays a synthetic caller (Sarvam REST TTS) that answers the agent's
                   questions in the chosen language, turn by turn

Limits: the synthetic caller is clean studio speech with no phone-network delay, so STT
accuracy here is optimistic and latency excludes the Plivo <-> handset leg. Real calls
remain the source of truth; this is for pipeline debugging and relative comparisons.

  python scripts/fake_plivo.py --mode converse --lang te
"""

from __future__ import annotations

import argparse
import asyncio
import audioop  # deprecated in 3.13, fine on the spike's pinned 3.11
import base64
import io
import json
import sys
import time
import uuid
import wave
from pathlib import Path

import httpx
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spike.config import (  # noqa: E402
    SPIKE_SECRET,
    default_config,
    env,
    make_lead,
    with_overrides,
)

CALLER_LINES = {
    "en": [
        "Yes, sure, go ahead.",
        "My name is Ravi.",
        "I am from Hyderabad.",
        "I would say eight.",
    ],
    "hi": ["हाँ, बिल्कुल, पूछिए।", "मेरा नाम रवि है।", "मैं हैदराबाद से हूँ।", "मैं आठ दूँगा।"],
    "te": [
        "అవును, అడగండి.",
        "నా పేరు రవి.",
        "నేను హైదరాబాద్ నుంచి మాట్లాడుతున్నాను.",
        "నేను ఎనిమిది ఇస్తాను.",
    ],
    "te-en": ["Yes, sure, అడగండి.", "నా name రవి.", "నేను Hyderabad నుంచి.", "నేను eight ఇస్తాను."],
}
# Real-estate lead callback (form: name Ravi, 2BHK): a caller who books a site visit.
REALESTATE_LINES = {
    "en": [
        "Yes, tell me.",
        "Yes, 2BHK, but 3BHK if the price is okay.",
        "Somewhere near Gachibowli or Kondapur.",
        "Around one crore twenty lakhs, in the next three months.",
        "Saturday morning works.",
    ],
    "hi": [
        "हाँ, बताइए।",
        "हाँ, टू बीएचके चाहिए।",
        "गाचीबौली के पास।",
        "करीब एक करोड़, अगले तीन महीने में लेना है।",
        "शनिवार सुबह ठीक है।",
    ],
    "te": [
        "అవును, చెప్పండి.",
        "అవును, టూ బీహెచ్‌కే కావాలి.",
        "గచ్చిబౌలి దగ్గర.",
        "ఒక కోటి వరకు, మూడు నెలల్లో తీసుకోవాలి.",
        "శనివారం పొద్దున ఓకే.",
    ],
    "te-en": [
        "Yes, చెప్పండి.",
        "అవును, 2BHK కావాలి.",
        "Gachibowli దగ్గర.",
        "One crore వరకు, three months లో.",
        "Saturday morning ఓకే.",
    ],
}
SARVAM_LANG_CODE = {"en": "en-IN", "hi": "hi-IN", "te": "te-IN", "te-en": "te-IN"}
FRAME_MS = 20


def synth(text: str, lang: str, rate: int) -> bytes:
    """Return 16-bit mono PCM at `rate` for one caller line, via Sarvam REST TTS."""
    r = httpx.post(
        "https://api.sarvam.ai/text-to-speech",
        headers={"api-subscription-key": env("SARVAM_API_KEY")},
        json={
            "text": text,
            "language_code": SARVAM_LANG_CODE[lang],
            "model": "bulbul:v3",
            "speaker": env("FAKE_CALLER_VOICE", "") or None,
            "speech_sample_rate": rate,
            "output_audio_codec": "wav",
        },
        timeout=30,
    )
    r.raise_for_status()
    wav_bytes = base64.b64decode(r.json()["audios"][0])
    with wave.open(io.BytesIO(wav_bytes)) as w:
        pcm = w.readframes(w.getnframes())
        if w.getframerate() != rate:
            pcm, _ = audioop.ratecv(pcm, 2, 1, w.getframerate(), rate, None)
    return pcm


class FakePlivo:
    def __init__(self, ws: websockets.ClientConnection, fmt: str) -> None:
        self.ws = ws
        self.fmt = fmt
        self.rate = 8000 if fmt == "mulaw8k" else 16000
        self.stream_id = str(uuid.uuid4())
        self.call_id = f"fake-{uuid.uuid4()}"
        self.seq = 0
        self.play_events = 0
        self.clears = 0
        self.last_audio_at = 0.0
        self.first_audio_after_send: float | None = None
        self.closed = False
        self.awaiting_reply = False
        self.reply_at: float | None = None
        # Recording: two PCM16 tracks on a shared timeline (what each side hears).
        self.t0 = time.monotonic()
        self.caller_track = bytearray()
        self.agent_track = bytearray()
        self.agent_cursor = 0  # byte offset where the next agent chunk plays (Plivo buffer)

    def _pos(self) -> int:
        """Current timeline position as a byte offset into a PCM16 track."""
        return int((time.monotonic() - self.t0) * self.rate) * 2

    @staticmethod
    def _write_at(track: bytearray, pos: int, pcm: bytes) -> None:
        end = pos + len(pcm)
        if len(track) < end:
            track.extend(b"\x00" * (end - len(track)))
        track[pos:end] = pcm

    def record_agent(self, payload: bytes) -> None:
        pcm = audioop.ulaw2lin(payload, 2) if self.fmt == "mulaw8k" else payload
        # Plivo queues playAudio and plays it in order, so a chunk starts when the
        # previous one ends, or now if the queue has drained.
        start = max(self._pos(), self.agent_cursor)
        self._write_at(self.agent_track, start, pcm)
        self.agent_cursor = start + len(pcm)

    def clear_agent(self) -> None:
        # clearAudio drops whatever Plivo had queued but not yet played.
        now = self._pos()
        del self.agent_track[now:]
        self.agent_cursor = now

    def save_wav(self, path: Path) -> None:
        n = max(len(self.caller_track), len(self.agent_track))
        left = bytes(self.caller_track.ljust(n, b"\x00"))
        right = bytes(self.agent_track.ljust(n, b"\x00"))
        stereo = audioop.add(audioop.tostereo(left, 2, 1, 0), audioop.tostereo(right, 2, 0, 1), 2)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(self.rate)
            w.writeframes(stereo)

    def encode(self, pcm: bytes) -> bytes:
        return audioop.lin2ulaw(pcm, 2) if self.fmt == "mulaw8k" else pcm

    async def start(self) -> None:
        ctype = "audio/x-mulaw" if self.fmt == "mulaw8k" else "audio/x-l16"
        await self.ws.send(
            json.dumps(
                {
                    "event": "start",
                    "sequenceNumber": 0,
                    "start": {
                        "callId": self.call_id,
                        "streamId": self.stream_id,
                        "accountId": "fake",
                        "tracks": ["inbound"],
                        "mediaFormat": {"encoding": ctype, "sampleRate": self.rate},
                    },
                }
            )
        )

    async def send_pcm(self, pcm: bytes) -> None:
        step = self.rate * FRAME_MS // 1000 * 2
        for i in range(0, len(pcm), step):
            if self.closed:
                return
            chunk = pcm[i : i + step].ljust(step, b"\x00")
            self._write_at(self.caller_track, self._pos(), chunk)
            self.seq += 1
            try:
                await self.ws.send(
                    json.dumps(
                        {
                            "event": "media",
                            "sequenceNumber": self.seq,
                            "streamId": self.stream_id,
                            "media": {
                                "track": "inbound",
                                "timestamp": str(self.seq * FRAME_MS),
                                "chunk": self.seq,
                                "payload": base64.b64encode(self.encode(chunk)).decode(),
                            },
                        }
                    )
                )
            except websockets.ConnectionClosed:
                self.closed = True  # agent hung up (end_call)
                return
            await asyncio.sleep(FRAME_MS / 1000)

    async def silence(self, secs: float) -> None:
        await self.send_pcm(b"\x00\x00" * int(self.rate * secs))

    async def receive(self) -> None:
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if msg.get("event") == "playAudio":
                    self.play_events += 1
                    self.last_audio_at = time.monotonic()
                    if self.awaiting_reply and self.reply_at is None:
                        self.reply_at = self.last_audio_at
                    self.record_agent(base64.b64decode(msg["media"]["payload"]))
                elif msg.get("event") == "clearAudio":
                    self.clears += 1
                    self.clear_agent()
        except websockets.ConnectionClosed:
            pass
        self.closed = True

    async def wait_agent_done(self, quiet: float = 1.2, max_wait: float = 30) -> None:
        """Stream silence until the agent has sent audio and then gone quiet."""
        t0 = time.monotonic()
        heard = self.play_events
        while not self.closed and time.monotonic() - t0 < max_wait:
            await self.silence(0.2)
            got_new = self.play_events > heard
            if got_new and time.monotonic() - self.last_audio_at > quiet:
                return


async def run(
    url: str, mode: str, lang: str, fmt: str, secs: float, turn: str, answers: list[str]
) -> int:
    async with websockets.connect(url, max_size=None) as ws:
        fake = FakePlivo(ws, fmt)
        await fake.start()
        recv = asyncio.create_task(fake.receive())
        if mode == "silence":
            await fake.silence(secs)
        else:
            lines = [(t, synth(t, lang, fake.rate)) for t in answers]
            await fake.wait_agent_done()  # disclosure + first question
            for text, pcm in lines:
                if fake.closed:
                    break
                print(f"caller says: {text}")
                await fake.send_pcm(pcm)
                sent_at = time.monotonic()
                fake.reply_at, fake.awaiting_reply = None, True
                await fake.wait_agent_done()
                fake.awaiting_reply = False
                if fake.reply_at is not None:
                    gap = fake.reply_at - sent_at
                    print(f"  agent audio started {gap:.2f}s after caller audio ended")
            await fake.silence(4)
        await ws.close()
        await recv
    stamp = time.strftime("%Y%m%d-%H%M%S")
    wav = Path(env("RESULTS_DIR", "results")) / "audio" / f"{stamp}_{mode}_{lang}_{fmt}_{turn}.wav"
    fake.save_wav(wav)
    print(f"call_id={fake.call_id} playAudio={fake.play_events} clearAudio={fake.clears}")
    print(f"recording: {wav.name} (left = caller, right = AI agent)")
    return 0 if fake.play_events else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="localhost:7860")
    ap.add_argument("--mode", choices=["silence", "converse"], default="converse")
    ap.add_argument("--secs", type=float, default=28, help="silence mode duration")
    ap.add_argument("--lang", default=None)
    ap.add_argument("--stt")
    ap.add_argument("--tts")
    ap.add_argument("--llm")
    ap.add_argument("--model", help="LLM model id")
    ap.add_argument("--fmt", default="mulaw8k", choices=["mulaw8k", "l16_16k"])
    ap.add_argument("--turn", choices=["timeout", "smart"])
    ap.add_argument("--agent", choices=["realestate", "survey"])
    ap.add_argument("--name", default="Ravi", help="realestate: name typed in the web form")
    ap.add_argument("--bhk", default="2BHK", help="realestate: flat type in the web form")
    ap.add_argument(
        "--answers",
        help='caller lines separated by "|", e.g. "అవును|నా పేరు గోకుల్|విజయవాడ|ఆ|రెండు"',
    )
    a = ap.parse_args()
    cfg = with_overrides(
        default_config(),
        language=a.lang,
        stt=a.stt,
        tts=a.tts,
        llm=a.llm,
        llm_model=a.model,
        audio_format=a.fmt,
        turn=a.turn,
        agent=a.agent,
    )
    if cfg.agent == "realestate":
        cfg = with_overrides(cfg, lead=make_lead(name=a.name, bhk=a.bhk))
    url = f"ws://{a.host}/ws?k={SPIKE_SECRET}&c={cfg.encode()}"
    default = REALESTATE_LINES if cfg.agent == "realestate" else CALLER_LINES
    answers = a.answers.split("|") if a.answers else default[cfg.language]
    return asyncio.run(
        run(url, a.mode, cfg.language, cfg.audio_format, a.secs, cfg.turn, answers)
    )


if __name__ == "__main__":
    raise SystemExit(main())
