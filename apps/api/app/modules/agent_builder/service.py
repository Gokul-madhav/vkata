"""Builds an agent from a short brief, and turns chat requests into agent changes.

Three model calls, each one structured-output request:
1. `questions`: options for five quick questions, tailored to the brief.
2. `build`: the whole agent (persona, greeting, call flow, details to collect, rules,
   objections). Saved as a new draft; nothing is published.
3. `assist`: a change request in plain words -> the new values of the fields it touches.
   Returned as a proposal; the user applies it through the normal draft update.

Model output is always checked again here: lengths are clipped to the config limits and the
result goes through the same validation as a manual edit (`prepare_config`).
"""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrgContext
from app.core.errors import AppError
from app.modules.agent_builder.llm import BuilderError, BuilderModel
from app.modules.agent_builder.schemas import (
    AssistIn,
    AssistOut,
    BriefIn,
    BuildIn,
    Proposal,
    QuestionsOut,
)
from app.modules.agents import service as agents
from app.modules.agents.catalog import LANGUAGES, LanguageCode
from app.modules.agents.config import AgentConfig
from app.modules.agents.models import Agent
from app.modules.agents.prompt import LANGUAGE_STYLE
from app.modules.appointments.service import DayHours
from app.modules.appointments.stated_hours import fill_calendar
from app.modules.audit import actions
from app.modules.audit.service import record

KINDS = ("text", "number", "yes_no", "choice", "date")
UI_LANGUAGE = {"en": "English", "te": "Telugu", "hi": "Hindi"}
MODE = {
    "bulk": "It calls a list of contacts, one after another, as an outbound campaign.",
    "instant": "It calls a new lead within seconds of their enquiry (they are expecting a call).",
    "inbound": "It answers calls that people make to the business.",
}


def builder_failed(e: BuilderError) -> AppError:
    return AppError("builder_failed", str(e), 503 if e.retryable else 502)


# ---------- helpers ----------


def _s(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _items(value: Any, limit: int, count: int) -> list[str]:
    if not isinstance(value, list):
        return []
    out = [_s(v, limit) for v in value]
    return [v for v in out if v][:count]


def _key(label: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:36] or "detail"
    if not base[0].isalpha():
        base = f"f_{base}"[:36]
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    taken.add(key)
    return key


def _style(language: str, natural: bool) -> str:
    name = LANGUAGES.get(language, "English")
    if not natural:
        return f"Write spoken lines in clear, polite, everyday {name}."
    return (
        f"Write spoken lines in natural, casual spoken {name}, the way people really talk on "
        f"the phone. {LANGUAGE_STYLE.get(language, '')}"
    )


def _string_list(description: str) -> dict[str, Any]:
    return {"type": "array", "description": description, "items": {"type": "string"}}


def _obj(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


# How people write each language's name in a brief.
_LANGUAGE_NAMES: dict[LanguageCode, str] = {
    "en-IN": "english|इंग्लिश|अंग्रेज़ी|अंग्रेजी|ఇంగ్లీష్|ఇంగ్లిష్|ఆంగ్లం|ஆங்கிலம்|இங்கிலீஷ்|ಇಂಗ್ಲಿಷ್|ഇംഗ്ലീഷ്"
    "|ইংরেজি|ইংলিশ|इंग्रजी|અંગ્રેજી|ਅੰਗਰੇਜ਼ੀ|ਅੰਗਰੇਜ਼ੀ|ଇଂରାଜୀ",
    "hi-IN": "hindi|हिंदी|हिन्दी|హిందీ|హింది|இந்தி|ஹிந்தி|ಹಿಂದಿ|ഹിന്ദി|হিন্দি|હિન્દી|ਹਿੰਦੀ|ହିନ୍ଦୀ",
    "te-IN": "telugu|तेलुगु|तेलुगू|తెలుగు|தெலுங்கு|ತೆಲುಗು|തെലുങ്ക്",
    "ta-IN": "tamil(?! nadu)|तमिल(?! नाडु)|తమిళం|తమిళ(?!నాడు)|தமிழ்(?!நாடு)|தமிழில்|ತಮಿಳು|തമിഴ്",
    "kn-IN": "kannada|कन्नड़|कन्नड|కన్నడ|கன்னடம்|ಕನ್ನಡ|കന്നഡ",
    "ml-IN": "malayalam|मलयालम|మలయాళం|மலையாளம்|ಮಲಯಾಳಂ|മലയാളം",
    "bn-IN": "bengali|bangla(?!desh)|बंगाली|बांग्ला(?!देश)|బెంగాలీ|பெங்காலி|বাংলা(?!দেশ)|বাঙ্গলা",
    "mr-IN": "marathi|मराठी|మరాఠీ|மராத்தி|ಮರಾಠಿ|മറാഠി",
    "gu-IN": "gujarati|gujrati|गुजराती|గుజరాతీ|குஜராத்தி|ગુજરાતી",
    "pa-IN": "punjabi|panjabi|पंजाबी|పంజాబీ|பஞ்சாபி|ਪੰਜਾਬੀ",
    "od-IN": "odia|oriya|ओडिया|उड़िया|उड़िया|ఒడియా|ஒடியா|ଓଡ଼ିଆ|ଓଡ଼ିଆ",
}
# "English medium school", "Hindi classes": what the business is about, not what the agent speaks.
_NOT_SPOKEN = re.compile(
    r"\s*(?:-\s*)?(?:medium|class|course|coaching|tuition|teacher|training|lesson|film|movie|"
    r"channel|news|paper|exam|book|song)",
    re.I,
)
_REFUSED = re.compile(
    r"(?:\bnot|\bno|\bnever|\bwithout|\bexcept|n't|\bdont)\s+(?:\w+\s+){0,2}$", re.I
)


def call_languages(body: BriefIn) -> list[LanguageCode]:
    """What the agent speaks, the language it opens in first. The picker says English until
    somebody changes it, so with English there, the languages the brief names lead."""
    found: list[tuple[int, LanguageCode]] = []
    for code, names in _LANGUAGE_NAMES.items():
        for m in re.finditer(names, body.brief, re.I):
            if not _NOT_SPOKEN.match(body.brief, m.end()) and not _REFUSED.search(
                body.brief[: m.start()]
            ):
                found.append((m.start(), code))
                break
    named = [code for _, code in sorted(found)]
    picked = [] if body.language == "en-IN" and named else [body.language]
    return list(dict.fromkeys([*picked, *named, "en-IN"]))


def _speaks(body: BriefIn) -> str:
    first, *others = [LANGUAGES[code] for code in call_languages(body)]
    also = f" It can also speak {', '.join(others)}." if others else ""
    return f"Call language: {first}.{also} {MODE[body.mode]}"


# ---------- 1. questions ----------

QUESTIONS_SCHEMA = _obj(
    {
        "agent_name": {"type": "string", "description": "A short Indian female first name."},
        "role": {"type": "string", "description": "Job title, e.g. 'Admissions Counsellor'."},
        "business_placeholder": {
            "type": "string",
            "description": "An example answer for 'What is the business and what does it "
            "offer?', fitted to the brief, starting with 'e.g.'.",
        },
        "next_step_options": _string_list("4 short options: what the caller should do next."),
        "collect_options": _string_list("4 to 6 short names of details to collect each call."),
        "objection": {
            "type": "string",
            "description": "The most likely objection, as the caller would say it, 2-4 words.",
        },
        "objection_options": _string_list("3 short ways the agent could respond to it."),
        "never_say_options": _string_list(
            "5 short things this agent must never say or promise, each starting with 'Never'."
        ),
    }
)

QUESTIONS_SYSTEM = """\
You help a business owner set up an AI phone agent in a few clicks. From their short brief, \
suggest options for five quick questions. Options are short (2-6 words), concrete and specific \
to this business, never generic filler. Write every option in {ui}. Use what the brief already \
says (for example, details it asks to collect go first in the collect options)."""


async def questions(llm: BuilderModel, body: BriefIn) -> QuestionsOut:
    user = f"<brief>\n{body.brief}\n</brief>\n{_speaks(body)}"
    try:
        reply = await llm.generate(
            system=QUESTIONS_SYSTEM.format(ui=UI_LANGUAGE[body.ui_language]),
            user=user,
            schema=QUESTIONS_SCHEMA,
            max_tokens=4000,
        )
    except BuilderError as e:
        raise builder_failed(e) from e
    d = reply.data
    return QuestionsOut(
        agent_name=_s(d.get("agent_name"), 40) or "Asha",
        role=_s(d.get("role"), 80),
        business_placeholder=_s(d.get("business_placeholder"), 300),
        next_step_options=_items(d.get("next_step_options"), 80, 5),
        collect_options=_items(d.get("collect_options"), 60, 8),
        objection=_s(d.get("objection"), 60),
        objection_options=_items(d.get("objection_options"), 80, 4),
        never_say_options=_items(d.get("never_say_options"), 80, 6),
    )


# ---------- 2. build ----------

_STEP = _obj(
    {
        "label": {"type": "string", "description": "2-5 words, e.g. 'Qualify project need'."},
        "instructions": {
            "type": "string",
            "description": "3-6 sentences in English addressed to the agent: what to say or "
            "ask in this step (one question at a time, in order), how to react to the "
            "caller's answers, what to skip if already known, what to do if they hesitate "
            "or don't know. No example line here.",
        },
        "example_line": {
            "type": "string",
            "description": "One natural sentence the agent could say in this step, in the "
            "call language, written the way people really talk on the phone.",
        },
        "move_on_when": {
            "type": "string",
            "description": "Concrete condition to go to the next step, tied to what was "
            "learned, e.g. 'once you know the project type, stack, deadline and budget'.",
        },
    }
)
_FIELD = _obj(
    {
        "label": {"type": "string"},
        "hint": {
            "type": "string",
            "description": "What exactly to find out and in what form, one line.",
        },
        "kind": {"type": "string", "enum": ["text", "number", "yes_no", "choice", "date"]},
        "choices": _string_list("Options when kind is 'choice', else empty."),
        "required": {"type": "boolean"},
    }
)
AGENT_SCHEMA = _obj(
    {
        "name": {"type": "string", "description": "The agent's first name."},
        "description": {"type": "string", "description": "One line: what this agent is for."},
        "primary_objective": {"type": "string"},
        "personality": {"type": "string"},
        "communication_style": {"type": "string"},
        "business_info": {
            "type": "string",
            "description": "Only facts the owner gave, as short lines (services, prices, "
            "timings, location, offers). Empty if none. Never invent facts.",
        },
        "faqs": {
            "type": "array",
            "description": "Questions callers are likely to ask that the owner's facts answer. "
            "Empty if the owner gave no facts. Never invent answers.",
            "items": _obj({"question": {"type": "string"}, "answer": {"type": "string"}}),
        },
        "greeting": {
            "type": "string",
            "description": "First words of the call, in the call language. May use {{name}} "
            "for the person's name.",
        },
        "call_flow": {"type": "array", "items": _STEP},
        "capture_fields": {"type": "array", "items": _FIELD},
        "conversation_rules": _string_list("Business-specific rules, imperative, max 10."),
        "objection_handling": {
            "type": "array",
            "items": _obj({"objection": {"type": "string"}, "response": {"type": "string"}}),
        },
        "closing_instructions": {"type": "string"},
        "end_call_conditions": _string_list("2-4 situations in which to end the call politely."),
    }
)

BUILD_SYSTEM = """\
You design AI voice agents that make and take phone calls for Indian businesses. From the \
owner's brief and answers, write the complete agent as JSON. The owner will use it as is, so \
it must be specific to this business and ready to call real people.

Language:
- Everything addressed to the agent (objective, personality, style, step instructions, rules, \
objection responses, closing) is in English ("Ask...", "Explain...").
- What the agent says aloud (the greeting, each step's example_line, objection responses' \
wording if quoted) is in the call language. {style}

Greeting (the first words when the call connects):
- Outbound (bulk or instant): one short line that checks you are speaking to the right \
person, using {{{{name}}}} for their name, e.g. Telugu "హలో అండి, {{{{name}}}} గారితో \
మాట్లాడుతున్నానా?", Hindi "हैलो जी, क्या मेरी बात {{{{name}}}} जी से हो रही है?", English \
"Hi, am I speaking with {{{{name}}}}?". The introduction and reason for the call come in \
step 1, after they answer. {{{{name}}}} is the only placeholder allowed anywhere.
- Inbound: greet, give the business name and the agent's name, and offer help. No placeholder.
- The agent introduces itself like a person from the team: its name and the business name \
the owner gave (if none was given, "from the <kind of business> team", never "from the \
company"). It does not say "AI assistant", "agent" or "bot" in the greeting or introduction, \
and no step tells it to. It is still an AI: if asked, it says so honestly, and it never \
claims to be human.

call_flow: 4 to 6 steps in call order. Use this shape, adapted to the business:
1. Context and reason for the call: who you are (agent name, business), why you are calling \
(what the person did, e.g. "you enquired on our Instagram ad"), and end with the first real \
question. For inbound: understand why they called.
2. Qualify / understand the need: ask for the details the owner wants, ONE question at a \
time in a sensible order; react briefly and naturally to each answer before the next \
question; skip anything already known; if they don't know an answer (e.g. budget), accept \
it and move on.
3. Value and doubts: briefly connect what they said to what the business offers (only facts \
the owner gave), answer questions, handle hesitation.
4. Next step: secure the owner's goal (meeting, site visit, demo, payment, callback): offer \
a concrete option and agree a date and time. If they want details sent, the agent says the \
team will send them; it never says it is sending something itself, or on WhatsApp, unless the \
owner said that details go out on WhatsApp.
5. Close: confirm what was agreed in one sentence, say what happens next, thank them warmly.
Add a step only when the business needs it. Every step has instructions, an example_line \
and a concrete move_on_when (the last step's move_on_when is empty).

capture_fields: every detail the owner wants collected, with a precise hint, plus the \
outcome fields the flow needs: the agreed next step or meeting time (kind "date"), the \
preferred contact channel when details will be sent, and "Interest level" (kind "choice", \
choices High, Medium, Low). Use "number" only for real numbers, "choice" for a fixed set.

conversation_rules: the owner's "never say" items and rules specific to this business only. \
General phone manners (short replies, one question at a time, politeness, language \
mirroring) are already built in: do not repeat them.

objection_handling: the objection the owner answered, plus 2-3 other objections this kind of \
caller really raises (busy now, already have someone, too costly, just enquiring, send \
details on WhatsApp), each with a short, honest response.

business_info and faqs: only facts the owner stated. Never invent prices, offers, \
addresses, timings, guarantees or names.

end_call_conditions: 2-4 situations (wrong person, not interested after one gentle try, \
asks not to be called, goal reached).

Sounding warm and human, not scripted:
- Example lines are short (under 20 words), warm and lively, the way a friendly person \
talks. Many start with a warm reaction ("అవునా అండి!", "సూపర్ అండి", "Oh nice!"), but vary \
them so neighbouring lines never start with the same word.
- Example lines respond to the answer instead of parroting it ("3 crore అంటే మీకు మంచి \
options ఉన్నాయి అండి!") and never read out a long list: ask an open question, naming at most \
two or three options.
- Be helpful, not a questionnaire: the qualify step says to point out good news as it comes \
up (the budget also fits a bigger option), and the value step says to bring up the offer \
that fits what the caller wants, on the agent's own initiative, one point per reply.
- communication_style describes a warm, cheerful, relaxed tone in words.

The agent's name is a short Indian female first name (the voices are female)."""


def _answers_text(body: BuildIn) -> str:
    a = body.answers
    lines: list[str] = []
    if a.business:
        lines.append(f"About the business: {a.business}")
    if a.next_step:
        lines.append(f"What the caller should do next: {a.next_step}")
    collect = [*a.collect, *([a.collect_more] if a.collect_more else [])]
    if collect:
        lines.append("Details to collect on each call: " + "; ".join(collect))
    if a.objection_response:
        said = a.objection or "a common objection"
        lines.append(f'When the caller says "{said}", the agent should: {a.objection_response}')
    never = [*a.never_say, *[x for x in a.never_say_more.splitlines() if x.strip()]]
    if never:
        lines.append("Never say or promise: " + "; ".join(never))
    return "\n".join(lines) or "(The owner skipped the questions: infer sensible defaults.)"


def _step_text(step: dict[str, Any]) -> str:
    """The step's instructions with its example line, the way the agent prompt reads them."""
    text = _s(step.get("instructions"), 2000)
    line = _s(step.get("example_line"), 400).strip("'\"")
    if line and line not in text:
        text = f"{text.rstrip()} For example: '{line}'"
    return text[:2000]


def _business_info(data: dict[str, Any]) -> str:
    """The owner's facts, then the likely questions they answer ("Q: ... A: ...")."""
    info = _s(data.get("business_info"), 4000)
    faqs = [
        f"Q: {_s(f.get('question'), 300)} A: {_s(f.get('answer'), 600)}"
        for f in (data.get("faqs") or [])
        if isinstance(f, dict) and _s(f.get("question"), 300) and _s(f.get("answer"), 600)
    ][:15]
    if faqs:
        info = (info + "\n\n" if info else "") + "Common questions:\n" + "\n".join(faqs)
    return info[:4000]


def config_from_build(data: dict[str, Any], body: BuildIn) -> tuple[str, dict[str, Any]]:
    """Clip the model's agent to the config limits and fill what it doesn't decide."""
    taken: set[str] = set()
    fields: list[dict[str, Any]] = []
    for f in data.get("capture_fields") or []:
        if not isinstance(f, dict) or not _s(f.get("label"), 80):
            continue
        kind = f.get("kind") if f.get("kind") in KINDS else "text"
        choices = _items(f.get("choices"), 60, 12)
        if kind == "choice" and len(choices) < 2:
            kind, choices = "text", []
        label = _s(f.get("label"), 80)
        fields.append(
            {
                "key": _key(label, taken),
                "label": label,
                "hint": _s(f.get("hint"), 300),
                "kind": kind,
                "choices": choices if kind == "choice" else [],
                "required": bool(f.get("required")),
            }
        )
    steps = [
        {
            "label": _s(s.get("label"), 120),
            "instructions": _step_text(s),
            "move_on_when": _s(s.get("move_on_when"), 300),
        }
        for s in (data.get("call_flow") or [])
        if isinstance(s, dict) and _s(s.get("label"), 120) and _s(s.get("instructions"), 2000)
    ][:12]
    objections = [
        {"objection": _s(o.get("objection"), 500), "response": _s(o.get("response"), 1000)}
        for o in (data.get("objection_handling") or [])
        if isinstance(o, dict) and _s(o.get("objection"), 500) and _s(o.get("response"), 1000)
    ][:30]
    config = {
        "description": _s(data.get("description"), 500),
        "primary_objective": _s(data.get("primary_objective"), 4000),
        "personality": _s(data.get("personality"), 4000),
        "communication_style": _s(data.get("communication_style"), 4000),
        "business_info": _business_info(data),
        "greeting": _s(data.get("greeting"), 1000),
        "call_flow": steps,
        "capture_fields": fields[:20],
        "conversation_rules": _items(data.get("conversation_rules"), 500, 30),
        "objection_handling": objections,
        "closing_instructions": _s(data.get("closing_instructions"), 4000),
        "end_call_conditions": _items(data.get("end_call_conditions"), 500, 20),
        "languages": call_languages(body),
    }
    name = _s(data.get("name"), 120) or "Asha"
    return name, config


async def build(
    session: AsyncSession, ctx: OrgContext, llm: BuilderModel, body: BuildIn, request: Request
) -> tuple[Agent, str]:
    user = (
        f"<brief>\n{body.brief}\n</brief>\n<answers>\n{_answers_text(body)}\n</answers>\n"
        f"{_speaks(body)}"
    )
    try:
        reply = await llm.generate(
            system=BUILD_SYSTEM.format(style=_style(call_languages(body)[0], body.natural_spoken)),
            user=user,
            schema=AGENT_SCHEMA,
            max_tokens=16000,
        )
    except BuilderError as e:
        raise builder_failed(e) from e
    name, raw = config_from_build(reply.data, body)
    config = agents.prepare_config(raw)
    agent = await agents.create_agent(session, ctx, name, config, request)
    return agent, reply.model


async def take_over_hours(
    session: AsyncSession, ctx: OrgContext, agent: Agent, body: BuildIn, request: Request
) -> list[DayHours] | None:
    """The opening hours from the brief go into the booking calendar, unless the business set
    its own: then the agent page only warns about a difference."""
    texts = [body.brief, body.answers.business]
    changed = await fill_calendar(session, ctx.organization_id, texts) or await fill_calendar(
        session, ctx.organization_id, agents.hours_texts(agents.config_of(agent))
    )
    if changed is None:
        return None
    before, after = changed
    record(
        session,
        action=actions.CALENDAR_SETTINGS_UPDATED,
        entity_type="organization",
        entity_id=ctx.organization_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before=before.model_dump(mode="json"),
        after={**after.model_dump(mode="json"), "from": "agent brief"},
        request=request,
    )
    return after.hours


# ---------- 3. assist ----------

EDITABLE: dict[str, str] = {
    "name": "string: the agent's name",
    "description": "string, max 500 chars",
    "primary_objective": "string, max 4000",
    "personality": "string, max 4000",
    "communication_style": "string, max 4000",
    "system_instructions": "string, max 4000: anything else the agent must know or do",
    "business_info": "string, max 4000: facts about the business",
    "greeting": "string, max 1000: spoken exactly as written in the first language",
    "languages": (
        "list of "
        + " | ".join(f'"{code}" ({label})' for code, label in LANGUAGES.items())
        + f". Any number from 1 to all {len(LANGUAGES)}; the first is the call language. To add "
        "one, keep the current ones and put the new one at the end. No other language is available"
    ),
    "speaking_speed": "number 0.5-2.0",
    "call_flow": "list of {label, instructions, move_on_when}, max 12 steps",
    "capture_fields": 'list of {key (snake_case), label, hint, kind: "text"|"number"|'
    '"yes_no"|"choice"|"date", choices (2+ when kind is choice, else []), required}',
    "conversation_rules": "list of strings, max 30",
    "objection_handling": "list of {objection, response}",
    "closing_instructions": "string, max 4000",
    "end_call_conditions": "list of strings, max 20",
    "max_call_duration_s": "integer 60-1800",
    "handoff": "{enabled: bool, rules: string, transfer_number: E.164 string or null}",
}

ASSIST_SCHEMA = _obj(
    {
        "reply": {
            "type": "string",
            "description": "1-3 short sentences to the owner: what you changed, or a "
            "clarifying question if the request is unclear.",
        },
        "changes": {
            "type": "array",
            "items": _obj(
                {
                    "field": {"type": "string", "enum": list(EDITABLE)},
                    "value_json": {
                        "type": "string",
                        "description": "The complete new value of the field, as JSON.",
                    },
                }
            ),
        },
    }
)

ASSIST_SYSTEM = """\
You are the assistant inside Vakta that edits a business's AI phone agent for its owner. The \
owner asks for changes in plain words; you return the new values of the fields that must \
change, and a short reply.

Rules:
- Change only what the request needs; everything else stays exactly as it is. For a list \
field, return the complete new list (keep the items that should stay).
- Instructions are in English, addressed to the agent. Spoken lines (greeting, example lines \
in call flow steps) are in the agent's call language, natural and spoken. The only \
placeholder allowed is {{{{name}}}} (the person's name, filled in on each call).
- When the first language changes, also return the greeting, rewritten in that language.
- Never invent facts about the business (prices, offers, addresses, guarantees). If the \
owner's request needs facts you don't have, ask for them and change nothing.
- The agent is an AI and must never be told to claim to be human or to hide that calls may \
be recorded.
- If the request is a question about the agent, answer it and change nothing.
- Write the reply in {ui}.

Fields you can change (JSON value types):
{fields}"""


def _agent_json(agent: Agent, config: AgentConfig) -> str:
    data = config.model_dump(mode="json")
    keep = {k: data[k] for k in EDITABLE if k in data}
    return json.dumps({"name": agent.name, **keep}, ensure_ascii=False, indent=1)


def _parse_changes(data: dict[str, Any]) -> tuple[str | None, dict[str, Any], str | None]:
    """(name, config patch, problem) from the model's change list."""
    name: str | None = None
    patch: dict[str, Any] = {}
    for c in data.get("changes") or []:
        if not isinstance(c, dict) or c.get("field") not in EDITABLE:
            continue
        try:
            value = json.loads(str(c.get("value_json", "")))
        except ValueError:
            return None, {}, f"The value for {c.get('field')} was not valid JSON."
        if c["field"] == "name":
            name = _s(value, 120) or None
        else:
            patch[str(c["field"])] = value
    return name, patch, None


def _fix_capture_keys(patch: dict[str, Any]) -> None:
    fields = patch.get("capture_fields")
    if not isinstance(fields, list):
        return
    taken: set[str] = set()
    for f in fields:
        if isinstance(f, dict):
            key = str(f.get("key") or "")
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key) or key in taken:
                key = _key(str(f.get("label") or "detail"), taken)
            taken.add(key)
            f["key"] = key


async def assist(llm: BuilderModel, agent: Agent, body: AssistIn) -> AssistOut:
    config = agents.config_of(agent)
    system = ASSIST_SYSTEM.format(
        ui=UI_LANGUAGE[body.ui_language],
        fields="\n".join(f"- {k}: {v}" for k, v in EDITABLE.items()),
    )
    history = "\n".join(f"{m.role}: {m.content}" for m in body.history[-12:])
    user = (
        f"<agent>\n{_agent_json(agent, config)}\n</agent>\n"
        + (f"<conversation>\n{history}\n</conversation>\n" if history else "")
        + f"<request>\n{body.message}\n</request>"
    )
    problem: str | None = None
    for _attempt in range(2):
        prompt = user if problem is None else f"{user}\n\nYour last answer was rejected: {problem}"
        try:
            reply = await llm.generate(
                system=system, user=prompt, schema=ASSIST_SCHEMA, max_tokens=16000
            )
        except BuilderError as e:
            raise builder_failed(e) from e
        text = _s(reply.data.get("reply"), 2000)
        name, patch, problem = _parse_changes(reply.data)
        if problem is None:
            _fix_capture_keys(patch)
            try:
                new = agents.prepare_config({**agent.draft_config, **patch}).model_dump(mode="json")
            except AppError as e:
                problem = f"{e}: {json.dumps(e.details, ensure_ascii=False)[:1500]}"
                continue
            changed = sorted(k for k in patch if new.get(k) != agent.draft_config.get(k))
            if name and name != agent.name:
                changed.insert(0, "name")
            if not changed:
                return AssistOut(reply=text, proposal=None)
            return AssistOut(
                reply=text,
                proposal=Proposal(
                    name=name if "name" in changed else None,
                    config={k: new[k] for k in changed if k != "name"},
                    changed=changed,
                    before={
                        k: (agent.name if k == "name" else agent.draft_config.get(k))
                        for k in changed
                    },
                    base_revision=agent.draft_revision,
                ),
            )
    raise AppError(
        "builder_failed", "The assistant couldn't make a valid change. Try rephrasing it.", 502
    )
