"""Plivo XML responses for the Answer URL (verified 2026-11-30, ADR 0002 #6).

<Stream> (plivo.com/docs/voice-agents/audio-streaming/xml/stream): the wss URL is the element
body; `bidirectional`, `keepCallAlive`, `contentType`, `streamTimeout`, `extraHeaders` (max 512
bytes, [A-Za-z0-9] values), `statusCallbackUrl`, `statusCallbackMethod`. With keepCallAlive the
stream runs exclusively; XML after it would run only once the stream disconnects, and the call
ends at the end of the XML.

<Speak> (plivo.com/docs/voice/xml/audio-output): `voice` WOMAN|MAN, `language` from a fixed
list that has no en-IN/hi-IN, so en-US is used for the interim spoken disclosures.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET


def _render(root: ET.Element) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(root, encoding="unicode")


def stream_response(
    *,
    ws_url: str,
    session_token: str,
    content_type: str,
    stream_timeout_s: int,
    status_callback_url: str,
    speak_text: str = "",
    wait_s: int = 0,
) -> str:
    root = ET.Element("Response")
    if wait_s > 0:
        # First element: Plivo waits this long before picking up (an incoming call keeps
        # ringing on the caller's phone). Routing XML docs, "Delayed Call Answer".
        ET.SubElement(root, "Wait", {"length": str(wait_s)})
    if speak_text:
        speak = ET.SubElement(root, "Speak", {"voice": "WOMAN", "language": "en-US"})
        speak.text = speak_text
    stream = ET.SubElement(
        root,
        "Stream",
        {
            "bidirectional": "true",
            "keepCallAlive": "true",
            "contentType": content_type,
            "streamTimeout": str(stream_timeout_s),
            "extraHeaders": f"t={session_token}",
            "statusCallbackUrl": status_callback_url,
            "statusCallbackMethod": "POST",
        },
    )
    stream.text = ws_url
    return _render(root)


def dial_response(*, to_e164: str, caller_id: str | None, timeout_s: int) -> str:
    """Bridge the caller to a person (Call Routing page, <Dial>/<Number>, read 2026-12-01):
    `callerId` and `timeout` are <Dial> attributes."""
    root = ET.Element("Response")
    attrs = {"timeout": str(timeout_s)}
    if caller_id:
        attrs["callerId"] = caller_id
    dial = ET.SubElement(root, "Dial", attrs)
    ET.SubElement(dial, "Number").text = to_e164
    return _render(root)


def hangup_response() -> str:
    root = ET.Element("Response")
    ET.SubElement(root, "Hangup")
    return _render(root)


def speak_hangup_response(text: str) -> str:
    """Say one sentence, then hang up (an incoming call we can't take)."""
    root = ET.Element("Response")
    speak = ET.SubElement(root, "Speak", {"voice": "WOMAN", "language": "en-US"})
    speak.text = text
    ET.SubElement(root, "Hangup")
    return _render(root)
