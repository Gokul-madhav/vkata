"""Summarise results/turns.csv into the Phase 0.5 latency table (markdown).

  python scripts/summarize.py            # print table
  python scripts/summarize.py --out results/summary.md

p50/p95 use only conversational turns (kind=turn), not the opening greeting.
Target: p50 < 1000 ms, p95 < 1600 ms.
"""

from __future__ import annotations

import argparse
import csv
import statistics
from collections import defaultdict
from pathlib import Path

STAGES = [
    "vad_stop_ms",
    "stt_final_ms",
    "turn_detect_ms",
    "llm_first_token_ms",
    "agg_ms",
    "tts_first_byte_ms",
]


def pct(values: list[int], q: float) -> int:
    if not values:
        return 0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round(q * (len(s) - 1))))
    return s[idx]


def to_int(v: str) -> int | None:
    return int(v) if v not in ("", None) else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="results/turns.csv")
    ap.add_argument("--out")
    a = ap.parse_args()

    rows = list(csv.DictReader(Path(a.csv).open(encoding="utf-8")))
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "turn":
            groups[r["combo"]].append(r)

    lines = [
        "| STT | TTS | LLM | Audio | Lang | Turn | Calls | Turns | p50 total | p95 total | "
        "median VAD / STT / turn / LLM / agg / TTS (ms) | Target |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for _combo, rs in sorted(groups.items()):
        totals = [int(r["total_ms"]) for r in rs if r["total_ms"]]
        p50, p95 = pct(totals, 0.5), pct(totals, 0.95)
        stage_medians = []
        for s in STAGES:
            vals = [v for v in (to_int(r[s]) for r in rs) if v is not None]
            stage_medians.append(str(round(statistics.median(vals))) if vals else "-")
        ok = "✅" if p50 < 1000 and p95 < 1600 else "❌"
        first = rs[0]
        lines.append(
            f"| {first['stt']} | {first['tts']} | {first['llm']} | {first['audio_format']} | "
            f"{first['language']} | {first.get('turn_strategy', '')} | "
            f"{len({r['call_id'] for r in rs})} | {len(rs)} | "
            f"{p50} | {p95} | "
            f"{' / '.join(stage_medians)} | {ok} |"
        )
    table = "\n".join(lines)
    print(table)
    if a.out:
        Path(a.out).write_text(table + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
