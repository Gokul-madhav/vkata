# ruff: noqa: E501  (HTML and CSS templates read better unwrapped)
"""The lead web page: its content (JSON the model writes, the owner can edit) and the HTML the api
serves at /p/{slug}.

The page is never free-form HTML from the model: the model fills a fixed shape (headline,
about, services, FAQs, one optional question for the form, an accent from a short list), it is
validated and clipped, and every value is HTML-escaped when rendered. The page carries no
script and a strict Content-Security-Policy.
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
}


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


class PageContent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    business_name: str = Field(min_length=1, max_length=80)
    headline: str = Field(min_length=1, max_length=120)
    subheadline: str = Field(default="", max_length=240)
    about: str = Field(default="", max_length=900)
    highlights: list[Item] = Field(default_factory=list, max_length=4)
    services: list[Item] = Field(default_factory=list, max_length=8)
    faqs: list[Faq] = Field(default_factory=list, max_length=6)
    form_title: str = Field(default="Get a call back", max_length=80)
    form_note: str = Field(default="", max_length=200)
    button_label: str = Field(default="Call me", max_length=30)
    question: Question | None = None
    location: str = Field(default="", max_length=120)
    accent: str = "violet"

    @field_validator(
        "business_name",
        "headline",
        "subheadline",
        "about",
        "form_title",
        "form_note",
        "button_label",
        "location",
        mode="before",
    )
    @classmethod
    def _squash(cls, v: Any) -> str:
        return " ".join(str(v or "").split())

    @field_validator("accent", mode="before")
    @classmethod
    def _accent(cls, v: Any) -> str:
        return v if v in ACCENTS else "violet"


def clip_page(data: dict[str, Any]) -> dict[str, Any]:
    """Model output -> stored page. Trims over-long text instead of refusing it."""
    limits = {
        "business_name": 80,
        "headline": 120,
        "subheadline": 240,
        "about": 900,
        "form_title": 80,
        "form_note": 200,
        "button_label": 30,
        "location": 120,
    }
    d = dict(data)
    for k, n in limits.items():
        if k in d:
            d[k] = " ".join(str(d[k] or "").split())[:n]
    for key, n, fields in (
        ("highlights", 4, {"title": 80, "text": 300}),
        ("services", 8, {"title": 80, "text": 300}),
        ("faqs", 6, {"q": 160, "a": 400}),
    ):
        items = d.get(key) or []
        d[key] = [
            {f: " ".join(str((it or {}).get(f, "")).split())[:m] for f, m in fields.items()}
            for it in items[:n]
            if isinstance(it, dict)
        ]
    q = d.get("question")
    if isinstance(q, dict):
        q = {
            "label": " ".join(str(q.get("label", "")).split())[:80],
            "options": q.get("options") or [],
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


def _items_schema(a: str, b: str, n: int) -> dict[str, Any]:
    return {
        "type": "array",
        "maxItems": n,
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
        "headline": {"type": "string"},
        "subheadline": {"type": "string"},
        "about": {"type": "string"},
        "highlights": _items_schema("title", "text", 4),
        "services": _items_schema("title", "text", 8),
        "faqs": _items_schema("q", "a", 6),
        "form_title": {"type": "string"},
        "form_note": {"type": "string"},
        "button_label": {"type": "string"},
        "question": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "label": {"type": "string"},
                "options": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
            },
            "required": ["label", "options"],
        },
        "location": {"type": "string"},
        "accent": {"type": "string", "enum": list(ACCENTS)},
    },
    "required": [
        "business_name",
        "headline",
        "subheadline",
        "about",
        "highlights",
        "services",
        "faqs",
        "form_title",
        "form_note",
        "button_label",
        "question",
        "location",
        "accent",
    ],
}

SYSTEM = """You write a one-page website for a small Indian business that wants new customers
to leave their phone number and get a call back from the business's AI phone assistant.

Rules:
- Use only facts from the brief. Never invent prices, awards, years in business, addresses,
  phone numbers, reviews or guarantees. If a fact is missing, write around it.
- Simple, warm, clear English a customer in India understands at a glance. No hype words
  ("revolutionary", "best in class"), no emojis.
- headline: under 10 words, says what the business does for the customer.
- subheadline: one sentence on why to leave a number (a quick call to help them).
- about: 2-4 short sentences.
- highlights: 3 or 4 short reasons to choose them, from the brief.
- services: what they offer, 3-6 items, one line each.
- faqs: 3-5 questions a customer would ask before calling, answered only from the brief
  (if the brief has no answer, say a team member will explain on the call).
- question: one useful question for the form that helps the call (e.g. "Which course are you
  interested in?") with 2-6 short options; label "" and no options if nothing fits.
- form_title, form_note (e.g. "We'll call you within a few minutes."), button_label (2-3 words).
- location: city or area if the brief says it, else "".
- accent: pick a colour that suits the business."""


def _brief(agent_name: str, description: str, business: str, objective: str, extra: str) -> str:
    parts = [
        f"Assistant name: {agent_name}",
        f"What the assistant does: {description}",
        f"Goal of the call: {objective}",
        f"Business information:\n{business}",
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
) -> dict[str, Any]:
    try:
        reply = await llm.generate(
            system=SYSTEM,
            user=_brief(agent_name, description, business, objective, extra),
            schema=SCHEMA,
            max_tokens=4000,
        )
    except BuilderError as e:
        raise AppError("page_build_failed", str(e), 503 if e.retryable else 502) from e
    return clip_page(reply.data)


EDIT_SYSTEM = """You change a small business's one-page website on the owner's request.
You get the current page as JSON and the request. Return the whole page in the same shape with
only the requested changes. Keep every other value exactly as it was. Never invent prices,
awards, addresses, phone numbers or reviews unless the owner's request states them."""


async def edit_page(llm: BuilderModel, page: dict[str, Any], request: str) -> dict[str, Any]:
    try:
        reply = await llm.generate(
            system=EDIT_SYSTEM,
            user=f"Current page:\n{json.dumps(page, ensure_ascii=False)}\n\nChange request:\n{request.strip()}",
            schema=SCHEMA,
            max_tokens=4000,
        )
    except BuilderError as e:
        raise AppError("page_edit_failed", str(e), 503 if e.retryable else 502) from e
    return clip_page(reply.data)


# ---------- HTML ----------

CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; "
    "base-uri 'none'; frame-ancestors *"
)


def _e(v: Any) -> str:
    return html.escape(str(v or ""), quote=True)


STYLE = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans","Noto Sans Telugu","Noto Sans Devanagari",sans-serif;color:#16151b;background:#f6f6f8;line-height:1.55}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
header{padding:18px 0}header .brand{font-weight:700;font-size:18px}
.hero{background:linear-gradient(135deg,var(--a),#16151b);color:#fff;border-radius:24px;padding:44px 32px;display:grid;gap:28px;grid-template-columns:1.2fr 1fr;align-items:start}
.hero h1{font-size:clamp(28px,4vw,42px);line-height:1.15;margin:0 0 12px;letter-spacing:-.02em}
.hero p{margin:0;opacity:.85;font-size:17px}.hero .loc{margin-top:14px;font-size:14px;opacity:.7}
form{background:#fff;color:#16151b;border-radius:18px;padding:22px;box-shadow:0 20px 50px -20px rgba(0,0,0,.45)}
form h2{margin:0 0 4px;font-size:20px}form .note{margin:0 0 14px;color:#6a6875;font-size:14px}
label{display:block;font-size:14px;font-weight:600;margin:12px 0 6px}
input[type=text],input[type=tel],select{width:100%;height:46px;border:1px solid #dcdae3;border-radius:10px;padding:0 12px;font-size:16px;background:#fff}
input:focus,select:focus{outline:2px solid var(--a);border-color:var(--a)}
.consent{display:flex;gap:10px;align-items:flex-start;font-weight:400;font-size:13px;color:#4a4855;margin-top:14px}
.consent input{margin-top:3px;width:18px;height:18px;accent-color:var(--a)}
button{margin-top:16px;width:100%;height:50px;border:0;border-radius:999px;background:var(--a);color:#fff;font-size:16px;font-weight:700;cursor:pointer}
section{padding:40px 0}section h2{font-size:24px;margin:0 0 16px;letter-spacing:-.01em}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
.card{background:#fff;border:1px solid #e7e5ec;border-radius:16px;padding:18px}.card b{display:block;margin-bottom:4px}
.card p{margin:0;color:#4a4855;font-size:15px}.about{font-size:17px;color:#33313b;max-width:760px}
details{background:#fff;border:1px solid #e7e5ec;border-radius:14px;padding:14px 18px;margin-bottom:10px}
summary{font-weight:600;cursor:pointer}details p{margin:8px 0 0;color:#4a4855}
footer{padding:30px 0 40px;color:#8a8895;font-size:13px;text-align:center}
.msg{background:#fff;border-radius:20px;padding:40px 28px;text-align:center;max-width:560px;margin:60px auto}
.msg h1{margin:0 0 10px;font-size:28px}.err{color:#b42318;font-size:14px;margin:10px 0 0}
@media(max-width:760px){.hero{grid-template-columns:1fr;padding:28px 20px}}
"""


def _doc(title: str, accent: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{_e(title)}</title><meta name="robots" content="noindex">'
        f"<style>:root{{--a:{accent}}}{STYLE}</style></head><body>{body}</body></html>"
    )


def _form(
    page: dict[str, Any], consent_text: str, error: str, values: dict[str, str], action: str
) -> str:
    q = page.get("question") or None
    extra = ""
    if q and q.get("label"):
        if q.get("options"):
            opts = "".join(
                f"<option{' selected' if values.get('question') == o else ''}>{_e(o)}</option>"
                for o in q["options"]
            )
            extra = (
                f'<label for="q">{_e(q["label"])}</label>'
                f'<select id="q" name="question"><option value="">Choose…</option>{opts}</select>'
            )
        else:
            extra = (
                f'<label for="q">{_e(q["label"])}</label>'
                f'<input type="text" id="q" name="question" maxlength="200" value="{_e(values.get("question"))}">'
            )
    err = f'<p class="err" role="alert">{_e(error)}</p>' if error else ""
    return (
        f'<form method="post" action="{_e(action)}">'
        f"<h2>{_e(page.get('form_title') or 'Get a call back')}</h2>"
        f'<p class="note">{_e(page.get("form_note"))}</p>'
        '<label for="n">Your name</label>'
        f'<input type="text" id="n" name="name" maxlength="120" autocomplete="name" required value="{_e(values.get("name"))}">'
        '<label for="p">Mobile number</label>'
        f'<input type="tel" id="p" name="phone" maxlength="20" autocomplete="tel" inputmode="tel" placeholder="98765 43210" required value="{_e(values.get("phone"))}">'
        f"{extra}"
        '<label class="consent"><input type="checkbox" name="consent" value="yes" required>'
        f"<span>{_e(consent_text)}</span></label>"
        '<input type="text" name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true">'
        f'<button type="submit">{_e(page.get("button_label") or "Call me")}</button>{err}'
        "</form>"
    )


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
        body = f'<div class="wrap" style="max-width:520px;padding-top:40px">{_form(simple, consent_text, error, vals, action)}</div>'
        return _doc(business, ACCENTS["violet"], body)
    accent = ACCENTS.get(page.get("accent", ""), ACCENTS["violet"])
    hi = "".join(
        f'<div class="card"><b>{_e(i["title"])}</b><p>{_e(i["text"])}</p></div>'
        for i in page.get("highlights") or []
    )
    sv = "".join(
        f'<div class="card"><b>{_e(i["title"])}</b><p>{_e(i["text"])}</p></div>'
        for i in page.get("services") or []
    )
    fq = "".join(
        f"<details><summary>{_e(i['q'])}</summary><p>{_e(i['a'])}</p></details>"
        for i in page.get("faqs") or []
    )
    loc = f'<p class="loc">{_e(page["location"])}</p>' if page.get("location") else ""
    body = (
        f'<div class="wrap"><header><span class="brand">{_e(page["business_name"])}</span></header>'
        f'<div class="hero"><div><h1>{_e(page["headline"])}</h1><p>{_e(page.get("subheadline"))}</p>{loc}</div>'
        f"{_form(page, consent_text, error, vals, action)}</div>"
        + (f'<section><div class="grid">{hi}</div></section>' if hi else "")
        + (
            f'<section><h2>About us</h2><p class="about">{_e(page.get("about"))}</p></section>'
            if page.get("about")
            else ""
        )
        + (f'<section><h2>What we offer</h2><div class="grid">{sv}</div></section>' if sv else "")
        + (f"<section><h2>Questions</h2>{fq}</section>" if fq else "")
        + f"<footer>{_e(page['business_name'])}</footer></div>"
    )
    return _doc(page["business_name"], accent, body)


def render_message(title: str, text: str, accent: str = ACCENTS["violet"]) -> str:
    body = f'<div class="wrap"><div class="msg"><h1>{_e(title)}</h1><p>{_e(text)}</p></div></div>'
    return _doc(title, accent, body)
