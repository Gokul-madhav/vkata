"""Score the call analysis against human corrections (Phase 7).

Input: the JSONL from GET /api/v1/analysis/dataset (calls with at least one correction).
Only fields a person corrected carry a human label, and people correct mistakes, so the
accuracy here is biased low. Use it to compare prompt versions and models on the same
dataset, not as an absolute accuracy figure.

Usage:
    python scripts/eval_analysis.py analysis-dataset.jsonl [--out docs/evals]

Writes docs/evals/analysis-<date>.md with per-field accuracy and a confusion table, grouped
by prompt version and model. Prints nothing from the transcripts.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FIELDS = (
    "outcome",
    "buying_intent",
    "sentiment",
    "engagement",
    "qualification",
    "next_action",
    "satisfaction_score",
)


def load(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for raw in f:
            if raw.strip():
                rows.append(json.loads(raw))
    return rows


def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_field: dict[str, dict[str, Any]] = {}
    for field in FIELDS:
        pairs = [(r["ai"].get(field), r["labels"][field]) for r in rows if field in r["labels"]]
        if not pairs:
            continue
        if field == "satisfaction_score":
            errors = [abs(int(a or 0) - int(h)) for a, h in pairs]
            by_field[field] = {"n": len(pairs), "mean_abs_error": sum(errors) / len(errors)}
            continue
        confusion = Counter((str(a), str(h)) for a, h in pairs)
        right = sum(n for (a, h), n in confusion.items() if a == h)
        by_field[field] = {"n": len(pairs), "accuracy": right / len(pairs), "confusion": confusion}
    return by_field


def render(rows: list[dict[str, Any]]) -> str:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[(r.get("prompt_version") or "?", r.get("model") or "?")].append(r)
    out = [
        f"# Call analysis evaluation, {datetime.now(UTC):%Y-%m-%d}",
        "",
        f"{len(rows)} corrected calls. Only corrected fields have a human label, so accuracy "
        "is biased low: compare versions with it, don't read it as an absolute score.",
        "",
    ]
    for (version, model), items in sorted(groups.items()):
        out += [f"## {version} · {model} ({len(items)} calls)", ""]
        out += ["| Field | Labelled | Accuracy / error |", "|---|---|---|"]
        result = score(items)
        for field, s in result.items():
            metric = (
                f"{s['accuracy']:.0%}"
                if "accuracy" in s
                else f"mean abs error {s['mean_abs_error']:.1f} points"
            )
            out.append(f"| {field} | {s['n']} | {metric} |")
        out.append("")
        for field, s in result.items():
            if "confusion" not in s:
                continue
            mistakes = [(k, n) for k, n in s["confusion"].most_common() if k[0] != k[1]]
            if mistakes:
                out.append(
                    f"**{field}**: most common mistakes (AI → human): "
                    + ", ".join(f"{a} → {h} x{n}" for (a, h), n in mistakes[:5])
                )
                out.append("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--out", type=Path, default=Path("docs/evals"))
    args = ap.parse_args()
    rows = load(args.dataset)
    if not rows:
        print("The dataset is empty: correct some analysed calls first.", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / f"analysis-{datetime.now(UTC):%Y-%m-%d}.md"
    target.write_text(render(rows), encoding="utf-8")
    print(f"Wrote {target} ({len(rows)} calls).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
