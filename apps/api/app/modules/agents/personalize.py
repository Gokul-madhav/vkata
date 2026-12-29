"""Per-call personalisation: the contact's name in the greeting and the system prompt.

An agent's greeting (and anything else in its prompt) may say `{{name}}` (also accepted:
`{{lead_name}}`, `{{customer_name}}`, `{{contact_name}}`, `{{first_name}}`). At call time it
becomes the contact's name: "హలో అండి, {{name}} గారితో మాట్లాడుతున్నానా?" -> "... Ravi గారితో ...".

Any other `{{field}}` is filled from the contact's own fields (`contacts.custom_fields`, the extra
columns of an import): `{{pending_amount}}` -> "20,000". A field this call has no value for is taken
out of the prompt (a marker in its place gets read aloud) and listed as not known, and a greeting
that needs it is not spoken. (Call of 2026-12-29: the agent said "pending underscore amount" aloud.)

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
ANY_PLACEHOLDER = re.compile(r"(?:₹\s*)?\{\{\s*([^{}\n]{1,60}?)\s*\}\}")
TEST_NAME = "Ravi"
MAX_NAME = 60
MAX_FIELD = 160
UNKNOWN_FIELDS = (
    "\n\n## Details this call does not have\n"
    "You do not know: {}. Example sentences above may have a gap there. Never guess these, never "
    'say a field name, and say the sentence naturally without them ("the fee is pending", "you '
    "can call the school\"). If the caller asks for one, say you don't have it and the team will "
    "tell them."
)
UNKNOWN_OPENING = (
    "You do not know the name of the person you are calling. Open the call yourself in one "
    "or two short sentences: greet them, say who you are and why you are calling, and check "
    "it is a good time. Never read out anything written in curly braces."
)
OPEN_YOURSELF = (
    "Open the call yourself in one or two short sentences: greet them, say who you are and why "
    "you are calling, and check it is a good time."
)


def clean_name(name: str | None) -> str:
    """A contact name safe to put in a prompt: one line, no braces or quotes, bounded."""
    text = " ".join(re.sub(r"[{}\"<>\\]", " ", str(name or "")).split())
    return text[:MAX_NAME].strip()


def uses_name(text: str) -> bool:
    return bool(PLACEHOLDER.search(text or ""))


def _key(text: str) -> str:
    return re.sub(r"[\s-]+", "_", text.strip().lower())


def _fill_fields(
    system_prompt: str, config: dict[str, Any], fields: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    """Every `{{field}}` that is not the name -> the contact's value, or marked as unknown."""
    values: dict[str, str] = {}
    for key, value in fields.items():
        # From an import: data, so one line, bounded, and nothing that looks like markup.
        text = " ".join(re.sub(r"[{}\[\]\"<>\\]", " ", str(value)).split())[:MAX_FIELD].strip()
        if text:
            values[_key(str(key))] = text
    missing: dict[str, None] = {}  # in order, each once

    def fill(m: re.Match[str]) -> str:
        if PLACEHOLDER.fullmatch(m.group(0)):
            return m.group(0)  # the name: personalize() below
        value = values.get(_key(m.group(1)))
        if value is None:
            missing[" ".join(re.split(r"[\s_-]+", m.group(1).strip()))] = None
            return ""
        return value if value.startswith("₹") or not m.group(0).startswith("₹") else f"₹{value}"

    greeting = str(config.get("greeting") or "")
    filled = ANY_PLACEHOLDER.sub(fill, greeting)
    opened = f'You then opened the call with: "{greeting}"'
    if missing:  # the greeting needs something we don't have: the agent opens the call itself
        filled = ""
        system_prompt = system_prompt.replace(opened, OPEN_YOURSELF)
    system_prompt = ANY_PLACEHOLDER.sub(fill, system_prompt)
    if filled != greeting:
        config = {**config, "greeting": filled}
    note = UNKNOWN_FIELDS.format(", ".join(missing)) if missing else ""
    return system_prompt + note, config


def personalize(
    system_prompt: str,
    config: dict[str, Any],
    name: str | None,
    fields: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """(system prompt, config) for one call. Unchanged when nothing uses a placeholder."""
    system_prompt, config = _fill_fields(system_prompt, config, fields or {})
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


# Incoming calls: the person called the business, so the outgoing greeting ("I'm calling
# about ...") is wrong. Used when the agent has no `inbound_greeting` of its own.
INBOUND_DEFAULTS = {
    "en-IN": "Hello, thank you for calling. How can I help you today?",
    "hi-IN": "नमस्ते, कॉल करने के लिए धन्यवाद। बताइए, आपकी क्या मदद करूँ?",
    "te-IN": "నమస్కారం అండి, కాల్ చేసినందుకు ధన్యవాదాలు. మీకు ఏ విధంగా సహాయం చేయగలను?",
    "ta-IN": "வணக்கம், அழைத்ததற்கு நன்றி. நான் உங்களுக்கு எப்படி உதவ முடியும்?",
    "kn-IN": "ನಮಸ್ಕಾರ, ಕರೆ ಮಾಡಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು. ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು?",
    "ml-IN": "നമസ്കാരം, വിളിച്ചതിന് നന്ദി. ഞാൻ നിങ്ങളെ എങ്ങനെ സഹായിക്കാം?",
    "bn-IN": "নমস্কার, কল করার জন্য ধন্যবাদ। বলুন, আপনাকে কীভাবে সাহায্য করতে পারি?",
    "mr-IN": "नमस्कार, कॉल केल्याबद्दल धन्यवाद. बोला, मी तुम्हाला कशी मदत करू?",
    "gu-IN": "નમસ્તે, કૉલ કરવા બદલ આભાર. બોલો, હું તમારી શું મદદ કરું?",
    "pa-IN": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ ਜੀ, ਕਾਲ ਕਰਨ ਲਈ ਧੰਨਵਾਦ। ਦੱਸੋ, ਤੁਹਾਡੀ ਕੀ ਮਦਦ ਕਰਾਂ?",
    "od-IN": "ନମସ୍କାର, କଲ୍ କରିଥିବାରୁ ଧନ୍ୟବାଦ। କୁହନ୍ତୁ, ଆପଣଙ୍କୁ କେମିତି ସାହାଯ୍ୟ କରିପାରିବି?",
}
INCOMING_NOTE = (
    "This is an incoming call: the person called your business's number. You did not call "
    "them, so never say you are calling them or ask if it is a good time. Find out what they "
    "need and help them towards your objective."
)


def inbound_greeting(config: dict[str, Any]) -> str:
    own = str(config.get("inbound_greeting") or "").strip()
    if own:
        return own
    languages = config.get("languages") or ["en-IN"]
    return INBOUND_DEFAULTS.get(str(languages[0]), INBOUND_DEFAULTS["en-IN"])


def for_incoming(system_prompt: str, config: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """(system prompt, config) for an incoming call: the incoming greeting replaces the
    outgoing one, and the prompt says the person called us. Run before `personalize`."""
    outgoing = str(config.get("greeting") or "")
    greeting = inbound_greeting(config)
    opened = f'You then opened the call with: "{greeting}"'
    if outgoing and f'You then opened the call with: "{outgoing}"' in system_prompt:
        system_prompt = system_prompt.replace(
            f'You then opened the call with: "{outgoing}"', opened
        )
    else:
        system_prompt = f"{system_prompt}\n\n{opened}"
    return f"{system_prompt}\n\n{INCOMING_NOTE}", {**config, "greeting": greeting}
