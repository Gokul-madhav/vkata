# ruff: noqa: E501  (HTML and CSS templates read better unwrapped)
"""The lead web page: its content (JSON the model writes, the owner can edit) and the HTML the api
serves at /p/{slug}.

The owner first gives a short brief (what the business does, for whom, where, what makes it
special, offers), picks a look and the form fields. The model writes polished, benefit-led copy
from those facts only. The page is never free-form HTML from the model: the model fills a fixed
shape, it is validated and clipped, and every value is HTML-escaped when rendered. The page
carries no script and a strict Content-Security-Policy.
"""

from __future__ import annotations

import html
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.errors import AppError
from app.modules.agent_builder.llm import BuilderError, BuilderModel

ACCENTS = {
    "violet": "#6d4aed",
    "teal": "#0f766e",
    "blue": "#2563eb",
    "green": "#15803d",
    "orange": "#c2410c",
    "rose": "#be123c",
    "slate": "#334155",
    "gold": "#a16207",
}

# The page's look. Each is a set of CSS variables (see THEMES below).
STYLES = ("fresh", "bold", "elegant", "warm", "minimal")

# Extra form fields the owner can add (name and mobile number are always there).
FORM_FIELDS: dict[str, str] = {
    "email": "Email",
    "city": "City / area",
    "best_time": "Best time to call",
    "service": "What are you looking for?",
    "budget": "Budget",
    "message": "Anything we should know?",
}
BEST_TIMES = ("Morning (9-12)", "Afternoon (12-4)", "Evening (4-8)", "Any time")


def _squash_text(v: Any) -> str:
    return " ".join(str(v or "").split())


def _clean_fields(v: Any) -> list[str]:
    seen: list[str] = []
    for f in v or []:
        if f in FORM_FIELDS and f not in seen:
            seen.append(f)
    return seen


class Item(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(default="", max_length=80)
    text: str = Field(default="", max_length=300)


class Faq(BaseModel):
    model_config = ConfigDict(extra="ignore")
    q: str = Field(default="", max_length=160)
    a: str = Field(default="", max_length=400)


class Question(BaseModel):
    """One optional extra question on the form ("Which course?")."""

    model_config = ConfigDict(extra="ignore")
    label: str = Field(default="", max_length=80)
    options: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("options", mode="before")
    @classmethod
    def _opts(cls, v: Any) -> list[str]:
        return [" ".join(str(o).split())[:60] for o in (v or []) if str(o).strip()][:8]


class PageBrief(BaseModel):
    """What the owner told us before the page was written (kept, so a rebuild starts from it)."""

    model_config = ConfigDict(extra="ignore")
    business_name: str = Field(default="", max_length=80)
    what_you_do: str = Field(default="", max_length=800)
    customers: str = Field(default="", max_length=400)
    location: str = Field(default="", max_length=120)
    strengths: str = Field(default="", max_length=800)
    offers: str = Field(default="", max_length=500)
    style: str = "fresh"
    accent: str = "auto"
    form_fields: list[str] = Field(default_factory=list)
    ask_question: bool = True

    @field_validator("business_name", "location", mode="before")
    @classmethod
    def _one_line(cls, v: Any) -> str:
        return _squash_text(v)

    @field_validator("what_you_do", "customers", "strengths", "offers", mode="before")
    @classmethod
    def _text(cls, v: Any) -> str:
        return str(v or "").strip()

    @field_validator("style", mode="before")
    @classmethod
    def _style(cls, v: Any) -> str:
        return v if v in STYLES else "fresh"

    @field_validator("accent", mode="before")
    @classmethod
    def _accent(cls, v: Any) -> str:
        return v if v in ACCENTS else "auto"

    @field_validator("form_fields", mode="before")
    @classmethod
    def _fields(cls, v: Any) -> list[str]:
        return _clean_fields(v)


class PageContent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    business_name: str = Field(min_length=1, max_length=80)
    tagline: str = Field(default="", max_length=60)
    headline: str = Field(min_length=1, max_length=120)
    subheadline: str = Field(default="", max_length=240)
    about: str = Field(default="", max_length=900)
    highlights: list[Item] = Field(default_factory=list, max_length=4)
    services: list[Item] = Field(default_factory=list, max_length=8)
    steps: list[Item] = Field(default_factory=list, max_length=3)
    faqs: list[Faq] = Field(default_factory=list, max_length=6)
    cta_title: str = Field(default="", max_length=90)
    cta_text: str = Field(default="", max_length=200)
    form_title: str = Field(default="Get a call back", max_length=80)
    form_note: str = Field(default="", max_length=200)
    button_label: str = Field(default="Call me", max_length=30)
    question: Question | None = None
    form_fields: list[str] = Field(default_factory=list)
    location: str = Field(default="", max_length=120)
    accent: str = "violet"
    style: str = "fresh"
    brief: PageBrief | None = None

    @field_validator(
        "business_name",
        "tagline",
        "headline",
        "subheadline",
        "about",
        "cta_title",
        "cta_text",
        "form_title",
        "form_note",
        "button_label",
        "location",
        mode="before",
    )
    @classmethod
    def _squash(cls, v: Any) -> str:
        return _squash_text(v)

    @field_validator("accent", mode="before")
    @classmethod
    def _accent(cls, v: Any) -> str:
        return v if v in ACCENTS else "violet"

    @field_validator("style", mode="before")
    @classmethod
    def _style(cls, v: Any) -> str:
        return v if v in STYLES else "fresh"

    @field_validator("form_fields", mode="before")
    @classmethod
    def _fields(cls, v: Any) -> list[str]:
        return _clean_fields(v)


TEXT_LIMITS = {
    "business_name": 80,
    "tagline": 60,
    "headline": 120,
    "subheadline": 240,
    "about": 900,
    "cta_title": 90,
    "cta_text": 200,
    "form_title": 80,
    "form_note": 200,
    "button_label": 30,
    "location": 120,
}
LIST_LIMITS: tuple[tuple[str, int, dict[str, int]], ...] = (
    ("highlights", 4, {"title": 80, "text": 300}),
    ("services", 8, {"title": 80, "text": 300}),
    ("steps", 3, {"title": 80, "text": 300}),
    ("faqs", 6, {"q": 160, "a": 400}),
)


def clip_page(data: dict[str, Any]) -> dict[str, Any]:
    """Model output -> stored page. Trims over-long text instead of refusing it."""
    d = dict(data)
    for k, n in TEXT_LIMITS.items():
        if k in d:
            d[k] = _squash_text(d[k])[:n]
    for key, n, fields in LIST_LIMITS:
        items = d.get(key) or []
        d[key] = [
            {f: _squash_text((it or {}).get(f, ""))[:m] for f, m in fields.items()}
            for it in items[:n]
            if isinstance(it, dict)
        ]
    q = d.get("question")
    if isinstance(q, dict):
        q = {
            "label": _squash_text(q.get("label", ""))[:80],
            "options": [
                _squash_text(o)[:60] for o in (q.get("options") or [])[:8] if str(o).strip()
            ],
        }
        d["question"] = q if q["label"] else None
    try:
        return PageContent.model_validate(d).model_dump()
    except ValidationError as e:
        raise AppError(
            "page_invalid",
            "The page content is not valid.",
            422,
            {"errors": e.errors(include_url=False, include_context=False)},
        ) from e


# Structured outputs take no maxItems / maxLength, so limits are said in words here and
# enforced by clip_page afterwards.
def _items_schema(a: str, b: str, n: int) -> dict[str, Any]:
    return {
        "type": "array",
        "description": f"At most {n} items.",
        "items": {
            "type": "object",
            "additionalProperties": False,
            "properties": {a: {"type": "string"}, b: {"type": "string"}},
            "required": [a, b],
        },
    }


SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "business_name": {"type": "string"},
        "tagline": {"type": "string"},
        "headline": {"type": "string"},
        "subheadline": {"type": "string"},
        "about": {"type": "string"},
        "highlights": _items_schema("title", "text", 4),
        "services": _items_schema("title", "text", 8),
        "steps": _items_schema("title", "text", 3),
        "faqs": _items_schema("q", "a", 6),
        "cta_title": {"type": "string"},
        "cta_text": {"type": "string"},
        "form_title": {"type": "string"},
        "form_note": {"type": "string"},
        "button_label": {"type": "string"},
        "question": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "label": {"type": "string"},
                "options": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "At most 8 short options.",
                },
            },
            "required": ["label", "options"],
        },
        "form_fields": {
            "type": "array",
            "items": {"type": "string", "enum": list(FORM_FIELDS)},
            "description": "Extra form fields. Keep exactly as given unless asked to change.",
        },
        "location": {"type": "string"},
        "accent": {"type": "string", "enum": list(ACCENTS)},
        "style": {"type": "string", "enum": list(STYLES)},
    },
    "required": [
        "business_name",
        "tagline",
        "headline",
        "subheadline",
        "about",
        "highlights",
        "services",
        "steps",
        "faqs",
        "cta_title",
        "cta_text",
        "form_title",
        "form_note",
        "button_label",
        "question",
        "form_fields",
        "location",
        "accent",
        "style",
    ],
}

SYSTEM = """You are a top conversion copywriter. You write a one-page website for a small Indian
business. Its single goal: a visitor trusts the business and leaves their phone number, and the
business's AI phone assistant calls them back within minutes.

Make the owner's plain notes sound premium, confident and inviting: turn features into clear
customer benefits, lead with what the customer gets, use vivid but simple words, short
sentences, strong verbs. Write like a polished brand, not a notice board.

Hard rules:
- Use only facts from the brief. Never invent prices, discounts, awards, years in business,
  numbers of customers, addresses, phone numbers, reviews, ratings or guarantees. Polish the
  wording of real facts; if a fact is missing, write around it.
- Clear English a customer in India understands at a glance. No emojis, no ALL CAPS, no
  cliches like "revolutionary", "best in class", "one-stop shop".

Fields:
- tagline: 2-5 words above the headline (e.g. "Hyderabad's cake studio"), from the brief.
- headline: 4-9 words, the promise to the customer. Make it memorable.
- subheadline: one sentence: what they get and that a quick call is the next step.
- about: 2-4 sentences that make the business feel real and trustworthy.
- highlights: 3-4 reasons to choose them. title 2-4 words, text one short sentence.
- services: 3-6 things they offer. title 2-5 words, text one benefit-led line.
- steps: exactly 3 steps of how it works, ending with the call (e.g. "Share your number",
  "We call in minutes", "Get your plan"). title 2-4 words, text one line.
- faqs: 3-5 questions a customer asks before calling, answered only from the brief (if the
  brief has no answer, say the team will explain on the call).
- cta_title, cta_text: a closing band that invites them to leave their number now.
- form_title (e.g. "Get a free call back"), form_note (e.g. "We'll call you within minutes.
  No spam."), button_label (2-3 words, action, e.g. "Call me now").
- question: one useful question that helps the call, with 2-6 short options; label "" and no
  options if the owner said no question or nothing fits.
- form_fields, style: copy exactly from the owner's choices.
- location: city or area from the brief, else "".
- accent: the owner's colour if given, else a colour that suits the business."""


def _brief(  # noqa: PLR0917
    agent_name: str,
    description: str,
    business: str,
    objective: str,
    extra: str,
    brief: PageBrief | None,
) -> str:
    parts = [
        f"Assistant name: {agent_name}",
        f"What the assistant does: {description}",
        f"Goal of the call: {objective}",
        f"Business information from the agent:\n{business}",
    ]
    if brief is not None:
        parts += [
            f"Business name: {brief.business_name}",
            f"What the business does (owner's words):\n{brief.what_you_do}",
            f"Their customers: {brief.customers}",
            f"Location: {brief.location}",
            f"What makes them special (owner's words):\n{brief.strengths}",
            f"Offers or prices the owner states: {brief.offers}",
            f"Look (style): {brief.style}",
            f"Colour (accent): {brief.accent if brief.accent != 'auto' else 'you choose'}",
            f"Form fields: {json.dumps(brief.form_fields)}",
            "Extra question on the form: "
            + ("yes, if one helps the call" if brief.ask_question else "no"),
        ]
    if extra.strip():
        parts.append(f"The owner also says: {extra.strip()}")
    return "\n\n".join(p for p in parts if p.split(":", 1)[-1].strip())


async def write_page(
    llm: BuilderModel,
    *,
    agent_name: str,
    description: str,
    business: str,
    objective: str,
    extra: str = "",
    brief: PageBrief | None = None,
) -> dict[str, Any]:
    try:
        reply = await llm.generate(
            system=SYSTEM,
            user=_brief(agent_name, description, business, objective, extra, brief),
            schema=SCHEMA,
            max_tokens=6000,
        )
    except BuilderError as e:
        raise AppError("page_build_failed", str(e), 503 if e.retryable else 502) from e
    data = dict(reply.data)
    if brief is not None:  # the owner's choices win over the model's
        data["style"] = brief.style
        data["form_fields"] = brief.form_fields
        if brief.accent != "auto":
            data["accent"] = brief.accent
        if not brief.ask_question:
            data["question"] = None
        if brief.business_name:
            data["business_name"] = brief.business_name
        data["brief"] = brief.model_dump()
    return clip_page(data)


EDIT_SYSTEM = """You change a small business's one-page website on the owner's request.
You get the current page as JSON and the request. Return the whole page in the same shape with
only the requested changes, written to the same polished standard. Keep every other value
exactly as it was. Never invent prices, awards, addresses, phone numbers, ratings or reviews
unless the owner's request states them."""


async def edit_page(llm: BuilderModel, page: dict[str, Any], request: str) -> dict[str, Any]:
    current = {k: v for k, v in page.items() if k != "brief"}
    try:
        reply = await llm.generate(
            system=EDIT_SYSTEM,
            user=f"Current page:\n{json.dumps(current, ensure_ascii=False)}\n\nChange request:\n{request.strip()}",
            schema=SCHEMA,
            max_tokens=6000,
        )
    except BuilderError as e:
        raise AppError("page_edit_failed", str(e), 503 if e.retryable else 502) from e
    return clip_page({**reply.data, "brief": page.get("brief")})


# ---------- HTML ----------

CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; "
    "base-uri 'none'; frame-ancestors *"
)


def _e(v: Any) -> str:
    return html.escape(str(v or ""), quote=True)


SANS = '"Inter","Segoe UI",system-ui,-apple-system,Roboto,"Noto Sans","Noto Sans Telugu","Noto Sans Devanagari",sans-serif'
SERIF = 'Georgia,"Iowan Old Style","Palatino Linotype","Book Antiqua",serif'

# Each look: page background, text, muted text, cards, lines, hero, corner radius, heading font.
THEMES: dict[str, dict[str, str]] = {
    "fresh": {
        "bg": "#f6f7fb", "ink": "#14131a", "muted": "#5b5966", "card": "#ffffff", "line": "#e6e5ee",
        "hero": "radial-gradient(1200px 500px at 10% -10%,color-mix(in srgb,var(--a) 22%,transparent),transparent),radial-gradient(900px 500px at 110% 10%,color-mix(in srgb,var(--a) 14%,transparent),transparent),#ffffff",
        "hero_ink": "#14131a", "hero_muted": "#4a4855", "r": "22px", "head": SANS, "band": "linear-gradient(120deg,var(--a),color-mix(in srgb,var(--a) 55%,#14131a))",
    },
    "bold": {
        "bg": "#0c0b10", "ink": "#f5f4f8", "muted": "#a9a6b4", "card": "#16151d", "line": "#26242f",
        "hero": "radial-gradient(900px 520px at 85% 0%,color-mix(in srgb,var(--a) 55%,transparent),transparent),radial-gradient(700px 420px at 0% 100%,color-mix(in srgb,var(--a) 30%,transparent),transparent),#0c0b10",
        "hero_ink": "#ffffff", "hero_muted": "#c9c6d4", "r": "18px", "head": SANS, "band": "linear-gradient(120deg,var(--a),#0c0b10)",
    },
    "elegant": {
        "bg": "#faf7f2", "ink": "#1f1b16", "muted": "#6b6258", "card": "#fffdf9", "line": "#e9e1d6",
        "hero": "linear-gradient(180deg,#f3ece2,#faf7f2)",
        "hero_ink": "#1f1b16", "hero_muted": "#5d554b", "r": "6px", "head": SERIF, "band": "linear-gradient(120deg,#1f1b16,color-mix(in srgb,var(--a) 70%,#1f1b16))",
    },
    "warm": {
        "bg": "#fff8f1", "ink": "#2a1d14", "muted": "#7a6352", "card": "#ffffff", "line": "#f1e2d3",
        "hero": "radial-gradient(1000px 520px at 0% 0%,#ffe1c7,transparent),radial-gradient(800px 480px at 100% 20%,color-mix(in srgb,var(--a) 20%,#ffe9d6),transparent),#fff3e6",
        "hero_ink": "#2a1d14", "hero_muted": "#6c5444", "r": "26px", "head": SANS, "band": "linear-gradient(120deg,var(--a),color-mix(in srgb,var(--a) 60%,#ff9a3c))",
    },
    "minimal": {
        "bg": "#ffffff", "ink": "#111111", "muted": "#5f5f66", "card": "#ffffff", "line": "#e7e7ea",
        "hero": "#ffffff", "hero_ink": "#111111", "hero_muted": "#4f4f56", "r": "10px", "head": SANS, "band": "#111111",
    },
}  # fmt: skip

STYLE = """
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font-family:var(--sans);color:var(--ink);background:var(--bg);line-height:1.6;-webkit-font-smoothing:antialiased}
a{color:inherit}.wrap{max-width:1120px;margin:0 auto;padding:0 22px}
h1,h2,h3{font-family:var(--head);letter-spacing:-.02em;line-height:1.12;margin:0}
.top{position:sticky;top:0;z-index:5;backdrop-filter:saturate(1.4) blur(10px);background:color-mix(in srgb,var(--bg) 82%,transparent);border-bottom:1px solid var(--line)}
.top .wrap{display:flex;align-items:center;gap:12px;height:64px;min-width:0}.top .wrap>span:nth-child(2){min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mark{width:36px;height:36px;border-radius:12px;background:var(--a);color:#fff;display:grid;place-items:center;font-weight:800;font-size:17px;flex:none}
.brand{font-weight:750;font-size:17px;font-family:var(--head)}.top .where{color:var(--muted);font-size:13px}
.go{margin-left:auto;background:var(--a);color:#fff;text-decoration:none;font-weight:700;font-size:14px;padding:10px 18px;border-radius:999px;white-space:nowrap;display:inline-block}
.hero{background:var(--hero);color:var(--hero-ink);border-bottom:1px solid var(--line)}
.hero .wrap{display:grid;grid-template-columns:1.15fr .85fr;gap:48px;align-items:center;padding-top:64px;padding-bottom:72px}
.eyebrow{display:inline-flex;align-items:center;gap:8px;font-size:13px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--a);background:color-mix(in srgb,var(--a) 12%,transparent);border:1px solid color-mix(in srgb,var(--a) 28%,transparent);padding:6px 12px;border-radius:999px;margin-bottom:18px}
.eyebrow:before{content:"";width:7px;height:7px;border-radius:50%;background:var(--a)}
.hero h1{font-size:clamp(32px,5.2vw,58px);font-weight:800;margin-bottom:18px;overflow-wrap:anywhere}
.hero .sub{font-size:clamp(17px,1.6vw,20px);color:var(--hero-muted);margin:0 0 26px;max-width:560px}
.ticks{list-style:none;padding:0;margin:0;display:grid;gap:10px}
.ticks li{display:flex;gap:10px;align-items:flex-start;font-weight:600}
.ticks li:before{content:"✓";flex:none;width:22px;height:22px;border-radius:50%;background:var(--a);color:#fff;font-size:13px;display:grid;place-items:center;margin-top:2px}
form{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:calc(var(--r) + 4px);padding:26px;box-shadow:0 30px 70px -30px rgba(20,10,40,.45),0 2px 6px rgba(0,0,0,.04);scroll-margin-top:90px}
form h2{font-size:22px;margin-bottom:6px}form .note{margin:0 0 6px;color:var(--muted);font-size:14px}
label{display:block;font-size:13.5px;font-weight:650;margin:14px 0 6px}
input[type=text],input[type=tel],input[type=email],select,textarea{width:100%;min-height:48px;border:1px solid var(--line);border-radius:12px;padding:0 14px;font:inherit;font-size:16px;background:var(--bg);color:var(--ink)}
textarea{padding:12px 14px;min-height:92px;resize:vertical}
input:focus,select:focus,textarea:focus{outline:3px solid color-mix(in srgb,var(--a) 30%,transparent);border-color:var(--a)}
.consent{display:flex;gap:10px;align-items:flex-start;font-weight:400;font-size:12.5px;color:var(--muted);margin-top:16px;line-height:1.45}
.consent input{margin-top:2px;width:18px;height:18px;accent-color:var(--a);flex:none}
button{margin-top:18px;width:100%;height:54px;border:0;border-radius:999px;background:var(--a);color:#fff;font:inherit;font-size:16.5px;font-weight:750;cursor:pointer;box-shadow:0 12px 24px -12px var(--a)}
button:hover{filter:brightness(1.08)}.secure{text-align:center;font-size:12px;color:var(--muted);margin:10px 0 0}
section{padding:76px 0}section.alt{background:color-mix(in srgb,var(--card) 60%,var(--bg));border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
.kicker{font-size:13px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--a);margin:0 0 10px}
section h2{font-size:clamp(26px,3.2vw,38px);margin-bottom:14px}.lead{color:var(--muted);font-size:17px;max-width:640px;margin:0 0 34px}
.grid{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(230px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:24px;transition:transform .2s,box-shadow .2s}
.card:hover{transform:translateY(-3px);box-shadow:0 20px 40px -24px rgba(20,10,40,.35)}
.card h3{font-size:18px;margin:0 0 6px}.card p{margin:0;color:var(--muted);font-size:15px}
.num{width:42px;height:42px;border-radius:12px;display:grid;place-items:center;font-weight:800;color:var(--a);background:color-mix(in srgb,var(--a) 12%,transparent);margin-bottom:14px;font-family:var(--head)}
.svc{border-top:4px solid var(--a)}
.about{display:grid;grid-template-columns:1.3fr .7fr;gap:40px;align-items:start}
.about .text{font-size:18px;margin:0;color:var(--ink)}
.side{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:24px}
.side b{display:block;font-size:15px;margin-bottom:4px}.side p{font-size:14px;color:var(--muted);margin:0 0 14px}
.steps{counter-reset:s;display:grid;gap:18px;grid-template-columns:repeat(3,1fr)}
.step{position:relative;background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:26px 24px}
.step:before{counter-increment:s;content:counter(s);position:absolute;top:-16px;left:24px;width:34px;height:34px;border-radius:50%;background:var(--a);color:#fff;font-weight:800;display:grid;place-items:center;box-shadow:0 0 0 6px var(--bg)}
.step h3{font-size:18px;margin:8px 0 6px}.step p{margin:0;color:var(--muted);font-size:15px}
details{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 22px;margin-bottom:12px}
summary{font-weight:700;cursor:pointer;list-style:none;display:flex;justify-content:space-between;gap:12px}
summary::-webkit-details-marker{display:none}summary:after{content:"+";color:var(--a);font-size:22px;line-height:1}
details[open] summary:after{content:"\\2013"}details p{margin:10px 0 0;color:var(--muted)}
.band{background:var(--band);color:#fff;border-radius:calc(var(--r) + 8px);padding:48px;display:flex;gap:28px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.band h2{color:#fff;font-size:clamp(24px,3vw,34px);margin-bottom:8px}.band p{margin:0;opacity:.88;max-width:560px}
.band a{background:#fff;color:#14131a;text-decoration:none;font-weight:750;padding:15px 26px;border-radius:999px;white-space:nowrap}
footer{padding:36px 0 46px;color:var(--muted);font-size:13px;text-align:center}
.msg{background:var(--card);border:1px solid var(--line);border-radius:24px;padding:48px 30px;text-align:center;max-width:560px;margin:80px auto;box-shadow:0 30px 70px -40px rgba(20,10,40,.4)}
.msg .ok{width:64px;height:64px;border-radius:50%;background:var(--a);color:#fff;font-size:30px;display:grid;place-items:center;margin:0 auto 18px}
.msg h1{font-size:30px;margin-bottom:10px}.msg p{color:var(--muted);margin:0}
.err{color:#b42318;font-size:14px;margin:12px 0 0;font-weight:600}
@media(max-width:860px){.hero .wrap,.about{grid-template-columns:minmax(0,1fr);gap:32px}.steps{grid-template-columns:1fr;gap:28px}.hero .wrap{padding-top:40px;padding-bottom:48px}section{padding:56px 0}.band{padding:32px}.top .where{display:none}}
"""


def _vars(style: str, accent: str) -> str:
    t = THEMES.get(style, THEMES["fresh"])
    return (
        f"--a:{accent};--sans:{SANS};--head:{t['head']};--bg:{t['bg']};--ink:{t['ink']};"
        f"--muted:{t['muted']};--card:{t['card']};--line:{t['line']};--hero:{t['hero']};"
        f"--hero-ink:{t['hero_ink']};--hero-muted:{t['hero_muted']};--r:{t['r']};--band:{t['band']}"
    )


def _doc(title: str, accent: str, body: str, style: str = "fresh") -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{_e(title)}</title><meta name="robots" content="noindex">'
        f"<style>:root{{{_vars(style, accent)}}}{STYLE}</style></head><body>{body}</body></html>"
    )


def _select(name: str, fid: str, label: str, options: list[str], value: str) -> str:
    opts = "".join(f"<option{' selected' if value == o else ''}>{_e(o)}</option>" for o in options)
    return (
        f'<label for="{fid}">{_e(label)}</label>'
        f'<select id="{fid}" name="{name}"><option value="">Choose…</option>{opts}</select>'
    )


def _extra_fields(page: dict[str, Any], values: dict[str, str]) -> str:
    out = []
    services = [s["title"] for s in page.get("services") or [] if s.get("title")]
    for f in page.get("form_fields") or []:
        label, v = FORM_FIELDS.get(f, ""), values.get(f, "")
        if f == "email":
            out.append(
                f'<label for="f-email">{label}</label><input type="email" id="f-email" name="email" maxlength="160" autocomplete="email" value="{_e(v)}">'
            )
        elif f == "best_time":
            out.append(_select("best_time", "f-time", label, list(BEST_TIMES), v))
        elif f == "service" and services:
            out.append(_select("service", "f-svc", label, [*services, "Something else"], v))
        elif f == "message":
            out.append(
                f'<label for="f-msg">{label}</label><textarea id="f-msg" name="message" maxlength="500">{_e(v)}</textarea>'
            )
        elif f in FORM_FIELDS:
            auto = ' autocomplete="address-level2"' if f == "city" else ""
            out.append(
                f'<label for="f-{f}">{label}</label><input type="text" id="f-{f}" name="{f}" maxlength="120"{auto} value="{_e(v)}">'
            )
    return "".join(out)


def _form(
    page: dict[str, Any], consent_text: str, error: str, values: dict[str, str], action: str
) -> str:
    q = page.get("question") or None
    extra = ""
    if q and q.get("label"):
        if q.get("options"):
            extra = _select("question", "q", q["label"], q["options"], values.get("question", ""))
        else:
            extra = (
                f'<label for="q">{_e(q["label"])}</label>'
                f'<input type="text" id="q" name="question" maxlength="200" value="{_e(values.get("question"))}">'
            )
    err = f'<p class="err" role="alert">{_e(error)}</p>' if error else ""
    return (
        f'<form id="form" method="post" action="{_e(action)}">'
        f"<h2>{_e(page.get('form_title') or 'Get a call back')}</h2>"
        f'<p class="note">{_e(page.get("form_note"))}</p>'
        '<label for="n">Your name</label>'
        f'<input type="text" id="n" name="name" maxlength="120" autocomplete="name" required value="{_e(values.get("name"))}">'
        '<label for="p">Mobile number</label>'
        f'<input type="tel" id="p" name="phone" maxlength="20" autocomplete="tel" inputmode="tel" placeholder="98765 43210" required value="{_e(values.get("phone"))}">'
        f"{_extra_fields(page, values)}{extra}"
        '<label class="consent"><input type="checkbox" name="consent" value="yes" required>'
        f"<span>{_e(consent_text)}</span></label>"
        '<input type="text" name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true">'
        f'<button type="submit">{_e(page.get("button_label") or "Call me")}</button>{err}'
        '<p class="secure">Your number is only used to call you back.</p>'
        "</form>"
    )


DEFAULT_STEPS = [
    {"title": "Share your number", "text": "Fill in the short form. It takes ten seconds."},
    {"title": "We call you in minutes", "text": "A friendly assistant calls you back quickly."},
    {"title": "Get what you need", "text": "Ask anything and take the next step on the call."},
]


def render_page(
    page: dict[str, Any] | None,
    *,
    business: str,
    consent_text: str,
    error: str = "",
    values: dict[str, str] | None = None,
    action: str = "lead",
) -> str:
    """The full page, or (no page built: the owner uses their own site) just the form."""
    vals = values or {}
    if not page:
        simple = {
            "form_title": f"Get a call back from {business}",
            "form_note": "Leave your number and we'll call you shortly.",
            "button_label": "Call me",
        }
        body = f'<div class="wrap" style="max-width:520px;padding-top:48px">{_form(simple, consent_text, error, vals, action)}</div>'
        return _doc(business, ACCENTS["violet"], body)
    accent = ACCENTS.get(page.get("accent", ""), ACCENTS["violet"])
    style = page.get("style") or "fresh"
    name = page["business_name"]
    loc = page.get("location") or ""
    button = _e(page.get("button_label") or "Call me")
    highlights = page.get("highlights") or []
    ticks = "".join(f"<li>{_e(i['title'])}</li>" for i in highlights[:3])
    hi = "".join(
        f'<div class="card"><div class="num">{n:02d}</div><h3>{_e(i["title"])}</h3><p>{_e(i["text"])}</p></div>'
        for n, i in enumerate(highlights, 1)
    )
    sv = "".join(
        f'<div class="card svc"><h3>{_e(i["title"])}</h3><p>{_e(i["text"])}</p></div>'
        for i in page.get("services") or []
    )
    st = "".join(
        f'<div class="step"><h3>{_e(i["title"])}</h3><p>{_e(i["text"])}</p></div>'
        for i in (page.get("steps") or DEFAULT_STEPS)[:3]
    )
    fq = "".join(
        f"<details><summary>{_e(i['q'])}</summary><p>{_e(i['a'])}</p></details>"
        for i in page.get("faqs") or []
    )
    tagline = page.get("tagline") or loc
    side = (
        '<div class="side">'
        + (f"<b>Where</b><p>{_e(loc)}</p>" if loc else "")
        + "<b>How to reach us</b><p>Leave your number and we call you back in minutes.</p>"
        + f'<a class="go" href="#form">{button}</a></div>'
    )
    body = (
        f'<header class="top"><div class="wrap"><span class="mark" aria-hidden="true">{_e(name[:1].upper())}</span>'
        f'<span><span class="brand">{_e(name)}</span>'
        + (f'<br><span class="where">{_e(loc)}</span>' if loc else "")
        + f'</span><a class="go" href="#form">{button}</a></div></header>'
        '<div class="hero"><div class="wrap"><div>'
        + (f'<span class="eyebrow">{_e(tagline)}</span>' if tagline else "")
        + f'<h1>{_e(page["headline"])}</h1><p class="sub">{_e(page.get("subheadline"))}</p>'
        + (f'<ul class="ticks">{ticks}</ul>' if ticks else "")
        + f"</div>{_form(page, consent_text, error, vals, action)}</div></div>"
        + (
            f'<section><div class="wrap"><p class="kicker">Why choose us</p><h2>Why people pick {_e(name)}</h2><div class="grid">{hi}</div></div></section>'
            if hi
            else ""
        )
        + (
            f'<section class="alt"><div class="wrap"><p class="kicker">What we offer</p><h2>Our services</h2><div class="grid">{sv}</div></div></section>'
            if sv
            else ""
        )
        + (
            f'<section><div class="wrap about"><div><p class="kicker">About us</p><h2>About {_e(name)}</h2><p class="text">{_e(page.get("about"))}</p></div>{side}</div></section>'
            if page.get("about")
            else ""
        )
        + f'<section class="alt"><div class="wrap"><p class="kicker">How it works</p><h2>Three simple steps</h2><p class="lead">{_e(page.get("form_note") or "Quick, simple and free.")}</p><div class="steps">{st}</div></div></section>'
        + (
            f'<section><div class="wrap"><p class="kicker">Questions</p><h2>Good to know</h2>{fq}</div></section>'
            if fq
            else ""
        )
        + f'<section style="padding-top:20px"><div class="wrap"><div class="band"><div><h2>{_e(page.get("cta_title") or "Ready to talk?")}</h2>'
        f"<p>{_e(page.get('cta_text') or 'Leave your number and we will call you back in minutes.')}</p></div>"
        f'<a href="#form">{button}</a></div></div></section>'
        f"<footer>© {_e(name)}" + (f" · {_e(loc)}" if loc else "") + "</footer>"
    )
    return _doc(name, accent, body, style)


def render_message(
    title: str, text: str, accent: str = ACCENTS["violet"], style: str = "fresh"
) -> str:
    ok = '<div class="ok" aria-hidden="true">✓</div>' if title.lower().startswith("thank") else ""
    body = (
        f'<div class="wrap"><div class="msg">{ok}<h1>{_e(title)}</h1><p>{_e(text)}</p></div></div>'
    )
    return _doc(title, accent, body, style)
