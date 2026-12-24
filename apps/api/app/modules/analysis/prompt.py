"""The analysis prompt. Versioned: change the text => bump PROMPT_VERSION, so every stored
analysis says which prompt produced it and the evaluation can compare versions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

PROMPT_VERSION = "call-analysis/v3"

SYSTEM = """You analyse recorded sales and service phone calls made by an AI voice agent for \
an Indian business. Callers often speak English, Hindi, Telugu or a mix (Hinglish, Tenglish); \
the transcript comes from speech recognition and may contain mistakes.

Read the whole transcript, then fill in every field of the required JSON.

Rules:
- Judge the person called (the "caller" lines), not the agent.
- Use only what was said in this call. If something is not discussed, say so with low \
confidence (for example buying_intent "unknown") rather than guessing.
- confidence is your honest probability (0 to 1) that the value is right.
- evidence: up to 3 short quotes copied exactly from the transcript (any language, as written), \
each with the [n] number of the line it comes from. Quote the caller where you can. Use no \
evidence rather than an inexact quote.
- outcome: "meeting_scheduled" when a visit, demo or meeting time was agreed; \
"callback_requested" when the person asked to be called back later; "interested" when they said \
what they want, gave a budget, or asked about price, features or location, and did not turn the \
offer down, even if they only want to think about it; "not_interested" when they turned it down or \
asked not to be called; "other" when none of these fits (wrong number, cut off, no real \
conversation, a complaint, or only small talk).
- qualification: compare with the call objective below. "needs_review" when it is unclear.
- next_action: what the business should do now.
- summary.call_back_at: when the person asked for a call at another time, that time in simple \
English as they said it ("today at 6 PM", "tomorrow evening"); otherwise "".
- summary: in English, factual, no invented details. Do not include phone numbers.
"""


@dataclass(frozen=True)
class Line:
    seq: int
    speaker: str
    text: str


def render_user(objective: str, lines: Sequence[Line], *, max_chars: int) -> str:
    """The call objective, then the numbered transcript. Over `max_chars` the middle is cut
    (beginning and end carry the outcome) and the cut is stated."""
    body = [f"[{ln.seq}] {ln.speaker.upper()}: {ln.text}" for ln in lines]
    text = "\n".join(body)
    if len(text) > max_chars:
        half = max_chars // 2
        text = f"{text[:half]}\n[... middle of the call omitted ...]\n{text[-half:]}"
    goal = objective.strip() or "Not given."
    return f"Call objective: {goal}\n\nTranscript:\n{text}"
