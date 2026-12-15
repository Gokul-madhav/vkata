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
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; form-action 'self'; "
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
body{margin:0;font-family:var(--sans);color:var(--ink);background:var(--bg);line-height:1.6;-webkit-font-smoothing:antialiased;overflow-x:hidden}
a{color:inherit}img{display:block;max-width:100%}.wrap{max-width:1160px;margin:0 auto;padding:0 22px}
h1,h2,h3{font-family:var(--head);letter-spacing:-.025em;line-height:1.1;margin:0}
.top{position:sticky;top:0;z-index:20;backdrop-filter:saturate(1.5) blur(14px);-webkit-backdrop-filter:saturate(1.5) blur(14px);background:color-mix(in srgb,var(--bg) 80%,transparent);border-bottom:1px solid color-mix(in srgb,var(--line) 70%,transparent)}
.top .wrap{display:flex;align-items:center;gap:12px;height:68px;min-width:0}.top .name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mark{width:40px;height:40px;border-radius:12px;background:linear-gradient(135deg,var(--a),color-mix(in srgb,var(--a) 55%,#000));color:#fff;display:grid;place-items:center;font-weight:800;font-size:18px;flex:none;box-shadow:0 6px 16px -6px var(--a)}
.logo{width:44px;height:44px;border-radius:12px;object-fit:contain;background:#fff;border:1px solid var(--line);padding:3px;flex:none}
.brand{font-weight:780;font-size:17px;font-family:var(--head)}.top .where{color:var(--muted);font-size:12.5px}
.go{margin-left:auto;background:var(--a);color:#fff;text-decoration:none;font-weight:700;font-size:14px;padding:11px 20px;border-radius:999px;white-space:nowrap;display:inline-flex;align-items:center;gap:8px;box-shadow:0 10px 22px -12px var(--a);transition:transform .2s,filter .2s}
.go:hover{transform:translateY(-1px);filter:brightness(1.08)}.go:before{content:"\\260E";font-size:15px}
.hero{position:relative;overflow:hidden;background:var(--hero);color:var(--hero-ink);isolation:isolate}
.hero:before{content:"";position:absolute;inset:0;z-index:-1;background-image:radial-gradient(color-mix(in srgb,var(--hero-ink) 14%,transparent) 1px,transparent 1.4px);background-size:22px 22px;-webkit-mask-image:linear-gradient(180deg,#000,transparent 75%);mask-image:linear-gradient(180deg,#000,transparent 75%);opacity:.55}
.orb{position:absolute;z-index:-1;border-radius:50%;filter:blur(60px);opacity:.5;background:var(--a);animation:float 14s ease-in-out infinite}
.orb.one{width:420px;height:420px;top:-140px;right:-80px}.orb.two{width:300px;height:300px;bottom:-120px;left:-90px;opacity:.28;animation-delay:-6s}
.hero.photo{background:linear-gradient(100deg,rgba(9,8,16,.9) 0%,rgba(9,8,16,.7) 42%,rgba(9,8,16,.25) 100%),var(--cover) center/cover no-repeat;color:#fff;--hero-ink:#fff;--hero-muted:rgba(255,255,255,.82)}
.hero.photo:before,.hero.photo .orb{display:none}
.hero .wrap{display:grid;grid-template-columns:1.1fr .9fr;gap:56px;align-items:center;padding-top:76px;padding-bottom:92px}
.eyebrow{display:inline-flex;align-items:center;gap:8px;font-size:12.5px;font-weight:750;letter-spacing:.06em;text-transform:uppercase;color:var(--a);background:color-mix(in srgb,var(--a) 12%,transparent);border:1px solid color-mix(in srgb,var(--a) 30%,transparent);padding:7px 14px;border-radius:999px;margin-bottom:20px}
.hero.photo .eyebrow{color:#fff;background:rgba(255,255,255,.14);border-color:rgba(255,255,255,.3);backdrop-filter:blur(8px)}
.eyebrow:before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor;box-shadow:0 0 0 4px color-mix(in srgb,currentColor 25%,transparent)}
.hero h1{font-size:clamp(34px,5.6vw,64px);font-weight:820;margin-bottom:20px;overflow-wrap:anywhere}
.hero h1 em{font-style:normal;background:linear-gradient(100deg,var(--a),color-mix(in srgb,var(--a) 50%,#ff8a3d));-webkit-background-clip:text;background-clip:text;color:transparent}
.hero.photo h1 em{background:none;color:#fff;text-decoration:underline;text-decoration-color:var(--a);text-decoration-thickness:6px;text-underline-offset:6px}
.hero .sub{font-size:clamp(17px,1.6vw,20px);color:var(--hero-muted);margin:0 0 28px;max-width:560px}
.ticks{list-style:none;padding:0;margin:0 0 30px;display:grid;gap:12px}
.ticks li{display:flex;gap:12px;align-items:flex-start;font-weight:620;font-size:16px}
.ticks li:before{content:"\\2713";flex:none;width:24px;height:24px;border-radius:50%;background:var(--a);color:#fff;font-size:13px;font-weight:800;display:grid;place-items:center;margin-top:1px;box-shadow:0 0 0 4px color-mix(in srgb,var(--a) 20%,transparent)}
.cta2{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.cta2 a.big{background:var(--a);color:#fff;text-decoration:none;font-weight:750;padding:15px 26px;border-radius:999px;box-shadow:0 16px 30px -14px var(--a)}
.cta2 span{font-size:14px;color:var(--hero-muted)}
.rise{animation:rise .8s cubic-bezier(.2,.7,.2,1) both}.d1{animation-delay:.08s}.d2{animation-delay:.16s}.d3{animation-delay:.24s}.d4{animation-delay:.32s}
.fwrap{position:relative}
.bubble{position:absolute;z-index:2;top:-22px;left:22px;display:flex;align-items:center;gap:10px;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:999px;padding:8px 16px 8px 8px;font-size:13px;font-weight:700;box-shadow:0 14px 30px -14px rgba(10,5,30,.45)}
.bubble i{position:relative;width:30px;height:30px;border-radius:50%;background:#16a34a;color:#fff;display:grid;place-items:center;font-style:normal;font-size:14px}
.bubble i:after{content:"";position:absolute;inset:0;border-radius:50%;border:2px solid #16a34a;animation:ping 1.8s ease-out infinite}
form{position:relative;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:calc(var(--r) + 6px);padding:34px 28px 26px;box-shadow:0 40px 80px -36px rgba(15,8,40,.55),0 2px 6px rgba(0,0,0,.05);scroll-margin-top:96px}
form h2{font-size:23px;margin-bottom:6px}form .note{margin:0 0 4px;color:var(--muted);font-size:14px}
label{display:block;font-size:13.5px;font-weight:650;margin:14px 0 6px}
input[type=text],input[type=tel],input[type=email],select,textarea{width:100%;min-height:50px;border:1.5px solid var(--line);border-radius:14px;padding:0 15px;font:inherit;font-size:16px;background:var(--bg);color:var(--ink);transition:border-color .15s,box-shadow .15s}
textarea{padding:12px 15px;min-height:92px;resize:vertical}
input:focus,select:focus,textarea:focus{outline:none;box-shadow:0 0 0 4px color-mix(in srgb,var(--a) 22%,transparent);border-color:var(--a)}
.consent{display:flex;gap:10px;align-items:flex-start;font-weight:400;font-size:12.5px;color:var(--muted);margin-top:16px;line-height:1.45}
.consent input{margin-top:2px;width:18px;height:18px;accent-color:var(--a);flex:none}
button{margin-top:18px;width:100%;height:56px;border:0;border-radius:999px;background:linear-gradient(135deg,var(--a),color-mix(in srgb,var(--a) 70%,#000));color:#fff;font:inherit;font-size:17px;font-weight:780;cursor:pointer;box-shadow:0 16px 30px -14px var(--a);transition:transform .2s,filter .2s}
button:hover{filter:brightness(1.08);transform:translateY(-1px)}.secure{text-align:center;font-size:12px;color:var(--muted);margin:12px 0 0}
.secure:before{content:"\\1F512  "}
.trust{position:relative;z-index:3;margin-top:-34px}
.trust .wrap>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:calc(var(--r) + 2px);overflow:hidden;box-shadow:0 24px 50px -36px rgba(15,8,40,.5)}
.trust p{margin:0;background:var(--card);padding:18px 20px;display:flex;gap:12px;align-items:center;font-weight:650;font-size:14.5px}
.trust b{flex:none;width:38px;height:38px;border-radius:12px;display:grid;place-items:center;background:color-mix(in srgb,var(--a) 12%,transparent);color:var(--a);font-size:17px}
section{padding:88px 0}section.alt{background:color-mix(in srgb,var(--card) 55%,var(--bg))}
.kicker{display:inline-flex;align-items:center;gap:10px;font-size:12.5px;font-weight:750;letter-spacing:.1em;text-transform:uppercase;color:var(--a);margin:0 0 12px}
.kicker:before{content:"";width:24px;height:2px;border-radius:2px;background:var(--a)}
section h2{font-size:clamp(28px,3.4vw,42px);margin-bottom:14px}.lead{color:var(--muted);font-size:17.5px;max-width:640px;margin:0 0 40px}
.head2{display:flex;justify-content:space-between;align-items:end;gap:24px;flex-wrap:wrap;margin-bottom:36px}.head2 .lead{margin:0}
.grid{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(240px,1fr))}
.card{position:relative;background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:28px;transition:transform .25s,box-shadow .25s,border-color .25s}
.card:hover{transform:translateY(-4px);box-shadow:0 26px 50px -30px rgba(15,8,40,.45);border-color:color-mix(in srgb,var(--a) 40%,var(--line))}
.card h3{font-size:19px;margin:0 0 8px}.card p{margin:0;color:var(--muted);font-size:15.5px}
.num{width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-weight:800;color:var(--a);background:color-mix(in srgb,var(--a) 12%,transparent);margin-bottom:18px;font-family:var(--head);font-size:15px}
.card.feat{background:linear-gradient(150deg,var(--a),color-mix(in srgb,var(--a) 55%,#0b0614));color:#fff;border-color:transparent;box-shadow:0 30px 60px -34px var(--a)}
.card.feat p{color:rgba(255,255,255,.85)}.card.feat .num{background:rgba(255,255,255,.18);color:#fff}
.svc{display:flex;flex-direction:column}.svc .ic{width:52px;height:52px;border-radius:16px;margin-bottom:18px;display:grid;place-items:center;font-weight:800;font-size:20px;color:#fff;background:linear-gradient(135deg,var(--a),color-mix(in srgb,var(--a) 50%,#ff8a3d));font-family:var(--head)}
.svc .ask{margin-top:auto;padding-top:16px;font-weight:700;font-size:14px;color:var(--a);text-decoration:none}.svc .ask:after{content:" \\2192";transition:margin .2s}.svc:hover .ask:after{margin-left:4px}
.gal{display:grid;gap:14px;grid-template-columns:repeat(4,1fr);grid-auto-rows:200px}
.gal div{border-radius:var(--r);background:var(--line) center/cover no-repeat;transition:transform .4s;box-shadow:0 20px 40px -30px rgba(15,8,40,.5)}
.gal div:hover{transform:scale(1.015)}.gal .g0{grid-column:span 2;grid-row:span 2}
.gal.n4 .g3{grid-column:span 2}.gal.n2{grid-template-columns:1fr 1fr;grid-auto-rows:320px}.gal.n2 .g0{grid-column:auto;grid-row:auto}
.gal.n3 .g0{grid-row:span 2}.gal.n3{grid-template-columns:2fr 1fr;grid-auto-rows:220px}.gal.n3 .g0{grid-column:auto}
.about{display:grid;grid-template-columns:1.15fr .85fr;gap:56px;align-items:center}
.about .text{font-size:18.5px;margin:0 0 26px;color:var(--ink)}
.pic{border-radius:calc(var(--r) + 8px);min-height:420px;background:var(--line) center/cover no-repeat;box-shadow:0 40px 80px -40px rgba(15,8,40,.55)}
.side{position:relative;overflow:hidden;background:var(--card);border:1px solid var(--line);border-radius:calc(var(--r) + 6px);padding:30px;box-shadow:0 30px 60px -40px rgba(15,8,40,.45)}
.side:before{content:"";position:absolute;width:220px;height:220px;right:-80px;top:-80px;border-radius:50%;background:color-mix(in srgb,var(--a) 14%,transparent)}
.side b{position:relative;display:block;font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin-bottom:4px}.side p{position:relative;font-size:17px;font-weight:650;margin:0 0 20px}
.facts{display:flex;flex-wrap:wrap;gap:10px;margin:0;padding:0;list-style:none}
.facts li{padding:8px 14px;border-radius:999px;background:color-mix(in srgb,var(--a) 10%,transparent);color:var(--ink);font-weight:650;font-size:14px}
.steps{counter-reset:s;display:grid;gap:22px;grid-template-columns:repeat(3,1fr);position:relative}
.steps:before{content:"";position:absolute;top:27px;left:12%;right:12%;border-top:2px dashed color-mix(in srgb,var(--a) 40%,transparent)}
.step{position:relative;text-align:center;padding:0 14px}
.step:before{counter-increment:s;content:counter(s);position:relative;margin:0 auto 18px;width:56px;height:56px;border-radius:50%;background:var(--a);color:#fff;font-weight:800;font-size:20px;display:grid;place-items:center;box-shadow:0 0 0 8px color-mix(in srgb,var(--a) 15%,var(--bg)),0 14px 30px -12px var(--a)}
.step h3{font-size:19px;margin:0 0 8px}.step p{margin:0;color:var(--muted);font-size:15.5px}
.faq{display:grid;grid-template-columns:.8fr 1.2fr;gap:56px;align-items:start}
details{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px 24px;margin-bottom:12px;transition:border-color .2s,box-shadow .2s}
details[open]{border-color:color-mix(in srgb,var(--a) 45%,var(--line));box-shadow:0 18px 40px -30px rgba(15,8,40,.45)}
summary{font-weight:700;font-size:16.5px;cursor:pointer;list-style:none;display:flex;justify-content:space-between;gap:12px;align-items:center}
summary::-webkit-details-marker{display:none}summary:after{content:"+";flex:none;width:30px;height:30px;border-radius:50%;display:grid;place-items:center;background:color-mix(in srgb,var(--a) 12%,transparent);color:var(--a);font-size:20px;line-height:1;transition:transform .25s}
details[open] summary:after{transform:rotate(45deg)}details p{margin:12px 0 0;color:var(--muted)}
.band{position:relative;overflow:hidden;background:var(--band);color:#fff;border-radius:calc(var(--r) + 12px);padding:60px 56px;display:flex;gap:28px;align-items:center;justify-content:space-between;flex-wrap:wrap;box-shadow:0 40px 80px -40px var(--a)}
.band:before,.band:after{content:"";position:absolute;border-radius:50%;border:1.5px solid rgba(255,255,255,.18)}
.band:before{width:380px;height:380px;right:-120px;top:-160px}.band:after{width:240px;height:240px;right:40px;bottom:-150px}
.band>*{position:relative}.band h2{color:#fff;font-size:clamp(26px,3.2vw,40px);margin-bottom:10px}.band p{margin:0;opacity:.9;max-width:560px;font-size:17px}
.band a{background:#fff;color:#14131a;text-decoration:none;font-weight:780;padding:17px 30px;border-radius:999px;white-space:nowrap;box-shadow:0 14px 30px -14px rgba(0,0,0,.5);transition:transform .2s}.band a:hover{transform:translateY(-2px)}
footer{border-top:1px solid var(--line);padding:34px 0 46px;color:var(--muted);font-size:13.5px}
footer .wrap{display:flex;align-items:center;gap:12px;flex-wrap:wrap}footer .brand{color:var(--ink)}footer .r{margin-left:auto}
.mbar{display:none}
.msg{background:var(--card);border:1px solid var(--line);border-radius:28px;padding:52px 32px;text-align:center;max-width:560px;margin:90px auto;box-shadow:0 40px 80px -44px rgba(15,8,40,.5)}
.msg .ok{width:72px;height:72px;border-radius:50%;background:var(--a);color:#fff;font-size:32px;display:grid;place-items:center;margin:0 auto 20px;box-shadow:0 0 0 10px color-mix(in srgb,var(--a) 15%,transparent);animation:pop .5s cubic-bezier(.2,.9,.3,1.4) both}
.msg h1{font-size:32px;margin-bottom:10px}.msg p{color:var(--muted);margin:0;font-size:17px}
.err{color:#b42318;font-size:14px;margin:12px 0 0;font-weight:600}
@keyframes rise{from{transform:translateY(16px)}to{transform:none}}
@keyframes float{0%,100%{transform:translate(0,0)}50%{transform:translate(-30px,24px)}}
@keyframes ping{0%{transform:scale(1);opacity:.8}100%{transform:scale(1.9);opacity:0}}
@keyframes pop{from{transform:scale(.4);opacity:0}to{transform:none;opacity:1}}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{animation:none!important;transition:none!important}}
@media(max-width:900px){.hero .wrap,.about,.faq{grid-template-columns:minmax(0,1fr);gap:40px}.hero .wrap{padding-top:44px;padding-bottom:76px}
.steps{grid-template-columns:1fr;gap:30px}.steps:before{display:none}section{padding:64px 0}.band{padding:38px 28px}.top .where{display:none}
.gal,.gal.n3{grid-template-columns:1fr 1fr;grid-auto-rows:160px}.gal.n3 .g0{grid-column:span 2;grid-row:auto}.gal.n2{grid-auto-rows:200px}.pic{min-height:260px}
.hero.photo{background:linear-gradient(180deg,rgba(9,8,16,.72),rgba(9,8,16,.88)),var(--cover) center/cover no-repeat}
.trust .wrap>div{grid-template-columns:1fr 1fr}.trust p{padding:14px;font-size:13px;gap:10px}.trust b{width:32px;height:32px;font-size:15px}.mbar{display:block;position:fixed;z-index:30;left:12px;right:12px;bottom:12px}.mbar a{display:flex;justify-content:center;align-items:center;gap:8px;height:54px;border-radius:999px;background:var(--a);color:#fff;font-weight:780;text-decoration:none;box-shadow:0 16px 34px -12px rgba(0,0,0,.45)}
.mbar a:before{content:"\\260E"}footer{padding-bottom:96px}.top .go{padding:10px 14px}}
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


def _headline(text: str) -> str:
    """Accent the end of the headline: after the last comma, else its last two words."""
    t = str(text or "")
    if ", " in t:
        head, _, tail = t.rpartition(", ")
        return f"{_e(head)}, <em>{_e(tail)}</em>"
    words = t.split()
    if len(words) < 4:
        return _e(t)
    return f"{_e(' '.join(words[:-2]))} <em>{_e(' '.join(words[-2:]))}</em>"


def _img(base: str, image_id: str) -> str:
    return f"url('{_e(base)}{image_id}')"  # ids are 32 hex chars (media.ID_RE)


def _gallery(base: str, photos: list[str]) -> str:
    n = min(len(photos), 5)
    tiles = "".join(
        f'<div class="g{i}" role="img" aria-label="Photo {i + 1}" style="background-image:{_img(base, p)}"></div>'
        for i, p in enumerate(photos[:5])
    )
    return f'<div class="gal n{n}">{tiles}</div>'


def render_page(
    page: dict[str, Any] | None,
    *,
    business: str,
    consent_text: str,
    error: str = "",
    values: dict[str, str] | None = None,
    action: str = "lead",
    media: dict[str, Any] | None = None,
    img_base: str = "",
) -> str:
    """The full page, or (no page built: the owner uses their own site) just the form."""
    vals = values or {}
    if not page:
        simple = {
            "form_title": f"Get a call back from {business}",
            "form_note": "Leave your number and we'll call you shortly.",
            "button_label": "Call me",
        }
        body = f'<div class="wrap" style="max-width:520px;padding-top:56px">{_form(simple, consent_text, error, vals, action)}</div>'
        return _doc(business, ACCENTS["violet"], body)
    m = media or {}
    logo = m.get("logo") if img_base else None
    photos: list[str] = list(m.get("photos") or []) if img_base else []
    accent = ACCENTS.get(page.get("accent", ""), ACCENTS["violet"])
    style = page.get("style") or "fresh"
    name = page["business_name"]
    loc = page.get("location") or ""
    button = _e(page.get("button_label") or "Call me")
    highlights = page.get("highlights") or []
    services = page.get("services") or []
    ticks = "".join(f"<li>{_e(i['title'])}</li>" for i in highlights[:3])
    hi = "".join(
        f'<div class="card{" feat" if n == 1 and len(highlights) > 1 else ""}"><div class="num">{n:02d}</div><h3>{_e(i["title"])}</h3><p>{_e(i["text"])}</p></div>'
        for n, i in enumerate(highlights, 1)
    )
    sv = "".join(
        f'<div class="card svc"><div class="ic" aria-hidden="true">{_e(str(i["title"])[:1].upper())}</div>'
        f'<h3>{_e(i["title"])}</h3><p>{_e(i["text"])}</p><a class="ask" href="#form">Ask about this</a></div>'
        for i in services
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
    mark = (
        f'<img class="logo" src="{_e(img_base)}{logo}" alt="{_e(name)} logo">'
        if logo
        else f'<span class="mark" aria-hidden="true">{_e(name[:1].upper())}</span>'
    )
    cover = photos[0] if photos else None
    about_pic = photos[1] if len(photos) == 2 else None
    gallery = photos[1:] if len(photos) >= 3 else []
    hero_cls, hero_style = (
        ("hero photo", f' style="--cover:{_img(img_base, cover)}"') if cover else ("hero", "")
    )
    trust = [
        ("⚡", "Call back in minutes"),
        ("✓", "Free, no obligation"),
        ("\U0001f512", "Your number stays private"),
    ]
    if loc:
        trust.append(("\U0001f4cd", loc))
    trust_html = "".join(f'<p><b aria-hidden="true">{i}</b>{_e(t)}</p>' for i, t in trust)
    facts = "".join(f"<li>{_e(i['title'])}</li>" for i in services[:4])
    side = (
        f'<div class="pic" role="img" aria-label="{_e(name)}" style="background-image:{_img(img_base, about_pic)}"></div>'
        if about_pic
        else '<div class="side">'
        + (f"<b>Where</b><p>{_e(loc)}</p>" if loc else "")
        + "<b>How it works</b><p>Leave your number. We call you back in minutes.</p>"
        + (f'<ul class="facts">{facts}</ul>' if facts else "")
        + "</div>"
    )
    body = (
        f'<header class="top"><div class="wrap">{mark}'
        f'<span class="name"><span class="brand">{_e(name)}</span>'
        + (f'<br><span class="where">{_e(loc)}</span>' if loc else "")
        + f'</span><a class="go" href="#form">{button}</a></div></header>'
        f'<div class="{hero_cls}"{hero_style}><span class="orb one"></span><span class="orb two"></span><div class="wrap"><div>'
        + (f'<span class="eyebrow rise">{_e(tagline)}</span>' if tagline else "")
        + f'<h1 class="rise d1">{_headline(page["headline"])}</h1><p class="sub rise d2">{_e(page.get("subheadline"))}</p>'
        + (f'<ul class="ticks rise d3">{ticks}</ul>' if ticks else "")
        + '</div><div class="fwrap rise d2"><div class="bubble" aria-hidden="true"><i>☎</i>We call you back in minutes</div>'
        + f"{_form(page, consent_text, error, vals, action)}</div></div></div>"
        f'<div class="trust"><div class="wrap"><div>{trust_html}</div></div></div>'
        + (
            f'<section><div class="wrap"><p class="kicker">Why choose us</p><h2>Why people pick {_e(name)}</h2><p class="lead">{_e(page.get("subheadline"))}</p><div class="grid">{hi}</div></div></section>'
            if hi
            else ""
        )
        + (
            f'<section class="alt"><div class="wrap"><div class="head2"><div><p class="kicker">What we offer</p><h2>Our services</h2></div>'
            f'<p class="lead">Tell us what you need and we will call you with the details.</p></div><div class="grid">{sv}</div></div></section>'
            if sv
            else ""
        )
        + (
            f'<section><div class="wrap"><p class="kicker">Gallery</p><h2>A look inside</h2><p class="lead">{_e(name)}{", " + _e(loc) if loc else ""}.</p>{_gallery(img_base, gallery)}</div></section>'
            if gallery
            else ""
        )
        + (
            f'<section{" class=" + chr(34) + "alt" + chr(34) if gallery else ""}><div class="wrap about"><div><p class="kicker">About us</p><h2>About {_e(name)}</h2><p class="text">{_e(page.get("about"))}</p>'
            f'<div class="cta2"><a class="big" href="#form">{button}</a><span>We call you back in minutes.</span></div></div>{side}</div></section>'
            if page.get("about")
            else ""
        )
        + f'<section class="alt"><div class="wrap" style="text-align:center"><p class="kicker">How it works</p><h2>Three simple steps</h2><p class="lead" style="margin-left:auto;margin-right:auto">{_e(page.get("form_note") or "Quick, simple and free.")}</p><div class="steps">{st}</div></div></section>'
        + (
            f'<section><div class="wrap faq"><div><p class="kicker">Questions</p><h2>Good to know</h2><p class="lead">Still unsure? Leave your number and ask us on the call.</p>'
            f'<div class="cta2"><a class="big" href="#form">{button}</a></div></div><div>{fq}</div></div></section>'
            if fq
            else ""
        )
        + f'<section style="padding-top:12px"><div class="wrap"><div class="band"><div><h2>{_e(page.get("cta_title") or "Ready to talk?")}</h2>'
        f"<p>{_e(page.get('cta_text') or 'Leave your number and we will call you back in minutes.')}</p></div>"
        f'<a href="#form">{button}</a></div></div></section>'
        f'<footer><div class="wrap">{mark}<span class="brand">{_e(name)}</span>'
        + (f"<span>· {_e(loc)}</span>" if loc else "")
        + f'<span class="r">© {_e(name)}</span></div></footer>'
        f'<div class="mbar"><a href="#form">{button}</a></div>'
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
