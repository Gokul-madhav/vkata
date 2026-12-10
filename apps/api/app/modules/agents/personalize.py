"""Per-call personalisation: the contact's name in the greeting and the system prompt.

An agent's greeting (and anything else in its prompt) may say `{{name}}` (also accepted:
`{{lead_name}}`, `{{customer_name}}`, `{{contact_name}}`, `{{first_name}}`). At call time it
becomes the contact's name: "హలో అండి, {{name}} గారితో మాట్లాడుతున్నానా?" -> "... Ravi గారితో ...".

When the name is not known (no contact, or a contact without a name) a greeting that needs it
is not spoken; the agent opens the call itself instead (the voice-engine runs the LLM when the
greeting is empty), and the prompt says the name is unknown. Nothing ever says "{{name}}" aloud.

The test consoles use TEST_NAME so the owner hears the greeting as a caller would.
"""

from __future__ import annotations

import re
from typing import Any

PLACEHOLDER = re.compile(
    r"\{\{\s*(?:name|lead_name|customer_name|contact_name|first_name)\s*\}\}", re.IGNORECASE
)
TEST_NAME = "Ravi"
MAX_NAME = 60
UNKNOWN_OPENING = (
    "You do not know the name of the person you are calling. Open the call yourself in one "
    "or two short sentences: greet them, say who you are and why you are calling, and check "
    "it is a good time. Never read out anything written in curly braces."
)


def clean_name(name: str | None) -> str:
    """A contact name safe to put in a prompt: one line, no braces or quotes, bounded."""
    text = " ".join(re.sub(r"[{}\"<>\\]", " ", str(name or "")).split())
    return text[:MAX_NAME].strip()


def uses_name(text: str) -> bool:
    return bool(PLACEHOLDER.search(text or ""))


def personalize(
    system_prompt: str, config: dict[str, Any], name: str | None
) -> tuple[str, dict[str, Any]]:
    """(system prompt, config) for one call. Unchanged when nothing uses the name."""
    greeting = str(config.get("greeting") or "")
    if not uses_name(greeting) and not uses_name(system_prompt):
        return system_prompt, config
    who = clean_name(name)
    out = dict(config)
    if who:
        out["greeting"] = PLACEHOLDER.sub(who, greeting)
        return PLACEHOLDER.sub(who, system_prompt), out
    if uses_name(greeting):
        out["greeting"] = ""  # the agent opens the call itself (no name to say)
        system_prompt = system_prompt.replace(
            f'You then opened the call with: "{greeting}"', UNKNOWN_OPENING
        )
    return PLACEHOLDER.sub("the customer", system_prompt), out
