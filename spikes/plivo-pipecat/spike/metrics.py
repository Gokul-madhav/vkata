"""Per-turn latency recording to CSV.

Uses Pipecat's UserBotLatencyObserver (1.17): one LatencyBreakdown per user->bot cycle,
anchored at the moment the caller actually stopped speaking (VAD stop adjusted for
stop_secs) and ending at BotStartedSpeakingFrame (first agent audio sent to Plivo).

Columns map to the master prompt's per-turn fields:
  vad_stop_ms        endpointing wait (silence the VAD waits out)
  stt_final_ms       transcription finalisation
  llm_first_token_ms LLM inference until first speakable text
  agg_ms             sentence aggregation before TTS
  tts_first_byte_ms  speech synthesis until first audio
  out_ms             output transport
  total_ms           end of caller speech -> first agent audio out of our server
Network time Plivo -> handset is NOT included (we cannot observe it server-side).
"""

from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import Any

from loguru import logger

from spike.config import RESULTS_DIR, CallConfig

COLUMNS = [
    "ts",
    "call_id",
    "combo",
    "stt",
    "tts",
    "llm",
    "audio_format",
    "language",
    "turn_strategy",
    "turn",
    "kind",
    "vad_stop_ms",
    "stt_final_ms",
    "turn_detect_ms",
    "llm_first_token_ms",
    "agg_ms",
    "tts_first_byte_ms",
    "out_ms",
    "other_ms",
    "total_ms",
    "stt_ttfb_ms",
    "llm_ttfb_ms",
    "tts_ttfb_ms",
]

KEY_TO_COLUMN = {
    "endpointing_wait": "vad_stop_ms",
    "transcription": "stt_final_ms",
    "turn_detection": "turn_detect_ms",
    "llm_inference": "llm_first_token_ms",
    "awaiting_speakable_text": "llm_first_token_ms",
    "sentence_aggregation": "agg_ms",
    "speech_synthesis": "tts_first_byte_ms",
    "output_transport": "out_ms",
}


def _ms(seconds: float) -> int:
    return round(seconds * 1000)


class TurnCsvWriter:
    def __init__(self, cfg: CallConfig, call_id: str) -> None:
        self._cfg = cfg
        self._call_id = call_id
        self._turn = 0
        self._path = Path(RESULTS_DIR) / "turns.csv"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            with self._path.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(COLUMNS)

    def _service_ttfb(self, breakdown: Any) -> dict[str, int]:
        out: dict[str, int] = {}
        for t in breakdown.ttfb:
            name = t.processor.lower()
            col = (
                "stt_ttfb_ms"
                if "stt" in name
                else "tts_ttfb_ms"
                if "tts" in name
                else "llm_ttfb_ms"
                if "llm" in name
                else None
            )
            if col and col not in out:
                out[col] = _ms(t.duration_secs)
        return out

    def record(self, breakdown: Any) -> None:
        kind = "greeting" if str(breakdown.measured_from or "").endswith("connected") else "turn"
        if kind == "turn":
            self._turn += 1
        row: dict[str, Any] = {c: "" for c in COLUMNS}
        row.update(
            ts=time.strftime("%Y-%m-%dT%H:%M:%S"),
            call_id=self._call_id,
            combo=self._cfg.label,
            stt=self._cfg.stt,
            tts=self._cfg.tts,
            llm=self._cfg.llm + (f":{self._cfg.llm_model}" if self._cfg.llm_model else ""),
            audio_format=self._cfg.audio_format,
            language=self._cfg.language,
            turn_strategy=self._cfg.turn,
            turn=self._turn if kind == "turn" else 0,
            kind=kind,
            total_ms=_ms(breakdown.total_secs),
        )
        sums: dict[str, int] = {}
        for c in breakdown.contributions:
            col = KEY_TO_COLUMN.get(c.key, "other_ms")
            sums[col] = sums.get(col, 0) + _ms(c.duration_secs)
        row.update(sums)
        row.update(self._service_ttfb(breakdown))
        with self._path.open("a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=COLUMNS).writerow(row)
        logger.info(
            f"[latency] {kind} {row['turn']} total={row['total_ms']}ms "
            f"vad={row['vad_stop_ms']} stt={row['stt_final_ms']} turn={row['turn_detect_ms']} "
            f"llm={row['llm_first_token_ms']} "
            f"tts={row['tts_first_byte_ms']}"
        )
        for line in breakdown.turn_contribution_lines():
            logger.debug(f"[latency]   {line}")
