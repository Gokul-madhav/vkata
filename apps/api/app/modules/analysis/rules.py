"""Follow-up rules: code, not the model, decides which tasks an analysed call creates.

They read the displayed values (AI, or a correction made before the analysis finished) and
never duplicate a task the voice agent already created on the call:

| Rule | When | Task |
|---|---|---|
| R1 | outcome callback_requested, or next_action follow_up | callback |
| R2 | next_action send_information | send_information |
| R3 | outcome meeting_scheduled, or next_action schedule_meeting | book_slot |
| R4 | next_action transfer_to_human | human_callback |
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.modules.analysis.models import CallAnalysis


@dataclass(frozen=True)
class NewTask:
    kind: str
    details: str
    source: str


def _details(row: CallAnalysis) -> str:
    summary = (row.result or {}).get("summary") or {}
    steps = [s for s in summary.get("next_steps") or [] if s]
    text = str(row.summary or summary.get("short") or "")
    if steps:
        text = f"{text}\nNext steps: " + "; ".join(steps)
    if at := str(summary.get("call_back_at") or "").strip():  # the owner must see it first
        text = f"Asked to be called: {at}\n{text}"
    return text.strip()[:2000]


def followups_for(row: CallAnalysis, existing_kinds: set[str]) -> list[NewTask]:
    out: list[NewTask] = []
    have = set(existing_kinds)

    def add(kind: str, rule: str, *, unless: set[str]) -> None:
        if have & ({kind} | unless):
            return
        have.add(kind)
        out.append(NewTask(kind=kind, details=_details(row), source=f"analysis:{rule}"))

    if row.outcome == "callback_requested" or row.next_action == "follow_up":
        add("callback", "R1", unless={"book_slot", "human_callback"})
    if row.next_action == "send_information":
        add("send_information", "R2", unless=set())
    if row.outcome == "meeting_scheduled" or row.next_action == "schedule_meeting":
        add("book_slot", "R3", unless=set())
    if row.next_action == "transfer_to_human":
        add("human_callback", "R4", unless=set())
    return out
