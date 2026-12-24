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
