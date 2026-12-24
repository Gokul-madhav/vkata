"""The structured result of a post-call analysis (master prompt section 5H).

Every label carries a confidence (0-1) and evidence quotes that point at transcript segments
(`seq`). The model is constrained to `OUTPUT_SCHEMA` (Claude structured outputs); the reply is
then validated again with these Pydantic models (ranges are not expressible in the API's
schema subset), and each evidence quote is checked against the transcript (`check_evidence`).
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Intent = Literal["high", "medium", "low", "unknown"]
Sentiment = Literal["positive", "neutral", "negative", "mixed"]
Engagement = Literal["high", "medium", "low"]
Qualification = Literal["qualified", "not_qualified", "needs_review"]
NextAction = Literal[
    "follow_up", "schedule_meeting", "send_information", "transfer_to_human", "no_action"
]
# What a conversation can end in. no_answer / busy / failed are telephony facts, never asked
# of the model (service.TELEPHONY_OUTCOMES).
ConversationOutcome = Literal[
    "interested", "not_interested", "callback_requested", "meeting_scheduled", "other"
]
Outcome = Literal[
    "interested",
    "not_interested",
    "callback_requested",
    "meeting_scheduled",
    "no_answer",
    "busy",
    "failed",
    "no_speech",
    "other",
]
ObjectionType = Literal["price", "timing", "trust", "competitor", "product_fit", "other"]

INTENTS = ("high", "medium", "low", "unknown")
SENTIMENTS = ("positive", "neutral", "negative", "mixed")
ENGAGEMENTS = ("high", "medium", "low")
QUALIFICATIONS = ("qualified", "not_qualified", "needs_review")
NEXT_ACTIONS = (
    "follow_up",
    "schedule_meeting",
    "send_information",
    "transfer_to_human",
    "no_action",
)
CONVERSATION_OUTCOMES = (
    "interested",
    "not_interested",
    "callback_requested",
    "meeting_scheduled",
    "other",
)
NO_SPEECH = "no_speech"  # picked up, but the person said nothing: decided by rule
OUTCOMES = (*CONVERSATION_OUTCOMES[:4], "no_answer", "busy", "failed", NO_SPEECH, "other")
OBJECTION_TYPES = ("price", "timing", "trust", "competitor", "product_fit", "other")

_Strict = ConfigDict(extra="forbid")


class Evidence(BaseModel):
    model_config = _Strict
    seq: int
    quote: str = Field(max_length=400)


class _Label(BaseModel):
    model_config = _Strict
    confidence: float = Field(ge=0, le=1)
    evidence: list[Evidence] = Field(default_factory=list, max_length=5)


class IntentLabel(_Label):
    value: Intent


class SentimentLabel(_Label):
    value: Sentiment


class EngagementLabel(_Label):
    value: Engagement


class QualificationLabel(_Label):
    value: Qualification


class NextActionLabel(_Label):
    value: NextAction


class OutcomeLabel(_Label):
    value: ConversationOutcome


class Satisfaction(_Label):
    score: int = Field(ge=0, le=100)


class Objection(BaseModel):
    model_config = _Strict
    type: ObjectionType
    detail: str = Field(max_length=300)
    evidence: list[Evidence] = Field(default_factory=list, max_length=3)


class Summary(BaseModel):
    model_config = _Strict
    short: str = Field(max_length=600)
    customer_requirements: list[str] = Field(default_factory=list, max_length=10)
    key_points: list[str] = Field(default_factory=list, max_length=10)
    next_steps: list[str] = Field(default_factory=list, max_length=10)
    call_back_at: str = Field(default="", max_length=100)  # v3: "today at 6 PM"


class CallAnalysisResult(BaseModel):
    model_config = _Strict
    outcome: OutcomeLabel
    buying_intent: IntentLabel
    sentiment: SentimentLabel
    satisfaction: Satisfaction
    engagement: EngagementLabel
    qualification: QualificationLabel
    next_action: NextActionLabel
    objections: list[Objection] = Field(default_factory=list, max_length=10)
    summary: Summary


# ---------- the JSON schema sent to the API (structured outputs subset) ----------


def _evidence_schema() -> dict[str, Any]:
    return {
        "type": "array",
        "description": "Up to 3 short verbatim quotes from the transcript that support this.",
        "items": {
            "type": "object",
            "properties": {
                "seq": {"type": "integer", "description": "The [n] number of the segment."},
                "quote": {"type": "string", "description": "Exact words from that segment."},
            },
            "required": ["seq", "quote"],
            "additionalProperties": False,
        },
    }


def _label(values: tuple[str, ...], description: str) -> dict[str, Any]:
    return {
        "type": "object",
        "description": description,
        "properties": {
            "value": {"type": "string", "enum": list(values)},
            "confidence": {"type": "number", "description": "0 to 1."},
            "evidence": _evidence_schema(),
        },
        "required": ["value", "confidence", "evidence"],
        "additionalProperties": False,
    }


def _strings(description: str) -> dict[str, Any]:
    return {"type": "array", "description": description, "items": {"type": "string"}}


OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "outcome": _label(CONVERSATION_OUTCOMES, "How the conversation ended."),
        "buying_intent": _label(INTENTS, "How likely the person is to buy."),
        "sentiment": _label(SENTIMENTS, "The person's overall feeling during the call."),
        "satisfaction": {
            "type": "object",
            "description": "How satisfied the person seemed with the call.",
            "properties": {
                "score": {"type": "integer", "description": "0 (very unhappy) to 100."},
                "confidence": {"type": "number", "description": "0 to 1."},
                "evidence": _evidence_schema(),
            },
            "required": ["score", "confidence", "evidence"],
            "additionalProperties": False,
        },
        "engagement": _label(ENGAGEMENTS, "How actively the person took part."),
        "qualification": _label(QUALIFICATIONS, "Whether the lead meets the call's objective."),
        "next_action": _label(NEXT_ACTIONS, "What the business should do next."),
        "objections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": list(OBJECTION_TYPES)},
                    "detail": {"type": "string"},
                    "evidence": _evidence_schema(),
                },
                "required": ["type", "detail", "evidence"],
                "additionalProperties": False,
            },
        },
        "summary": {
            "type": "object",
            "properties": {
                "short": {"type": "string", "description": "2-3 sentences, in English."},
                "customer_requirements": _strings("What the person wants, in English."),
                "key_points": _strings("Facts from the call, in English."),
                "next_steps": _strings("Agreed next steps, in English."),
                "call_back_at": {
                    "type": "string",
                    "description": 'The time they asked to be called at, or "".',
                },
            },
            "required": [
                "short",
                "customer_requirements",
                "key_points",
                "next_steps",
                "call_back_at",
            ],
            "additionalProperties": False,
        },
    },
    "required": [
        "outcome",
        "buying_intent",
        "sentiment",
        "satisfaction",
        "engagement",
        "qualification",
        "next_action",
        "objections",
        "summary",
    ],
    "additionalProperties": False,
}


# ---------- evidence check ----------

_SPACE = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _SPACE.sub(" ", text).strip().casefold().strip(" .,!?\"'")


def check_evidence(result: dict[str, Any], segments: dict[int, str]) -> int:
    """Drop evidence that doesn't point at a real segment or isn't (nearly) verbatim there.
    Mutates `result`; returns how many quotes were dropped."""
    dropped = 0

    def keep(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nonlocal dropped
        out = []
        for e in items:
            text = segments.get(int(e.get("seq", -1)))
            quote = _norm(str(e.get("quote", "")))
            if text is not None and quote and quote in _norm(text):
                out.append(e)
            else:
                dropped += 1
        return out

    for key, value in result.items():
        if isinstance(value, dict) and isinstance(value.get("evidence"), list):
            value["evidence"] = keep(value["evidence"])
        elif key == "objections" and isinstance(value, list):
            for o in value:
                o["evidence"] = keep(o.get("evidence") or [])
    return dropped
