"""Words the caller is likely to say that speech-to-text tends to mishear (place names,
project names, options), taken from the agent's own config and sent to Sarvam as hints.

Sarvam saaras:v4 takes at most 50 key terms of up to 64 characters, set when the
connection opens. Sources, in order:
0. words any caller may use to ask who is calling ("Is this AI?", "which ad?"): on a real call
   (2026-12-26) they were misheard, so the agent's answers made no sense;
1. the choices of the agent's capture fields (e.g. "Kokapet", "3 BHK");
2. names in the business info: capitalised or all-caps Latin words that are not the first
   word of a sentence or of a "Q:"/"A:" line ("projects in Kokapet, KPHB and Ameerpet").
"""

from __future__ import annotations

import re
from typing import Any

MAX_TERMS = 50
MAX_TERM_CHARS = 64
WHO_IS_CALLING = ("AI", "robot", "human", "ad")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9&'-]*")
# A sentence starts at the beginning of the text or a line, after . ! ? : or an opening bracket.
_STARTS = re.compile(r"(?:^|[.!?:(\n])\s*$")


def _names(text: str) -> list[str]:
    found: list[str] = []
    for m in _WORD.finditer(text):
        word = m.group(0)
        if len(word) < 2 or not (word[0].isupper() or word.isupper()):
            continue
        if _STARTS.search(text[: m.start()]):
            continue  # first word of a sentence: capitalised for grammar, not a name
        found.append(word)
    return found


def stt_keyterms(config: dict[str, Any]) -> list[str]:
    terms: list[str] = []
    for field in config.get("capture_fields") or []:
        if isinstance(field, dict):
            terms.extend(str(c) for c in (field.get("choices") or []))
    terms.extend(_names(str(config.get("business_info") or "")))
    out: list[str] = []
    seen: set[str] = set()
    for raw in (*WHO_IS_CALLING, *terms):
        term = " ".join(raw.split())[:MAX_TERM_CHARS]
        if term and term.lower() not in seen:
            seen.add(term.lower())
            out.append(term)
    return out[:MAX_TERMS]
