"""Reading the start of a Plivo audio stream (the rest is Pipecat's PlivoFrameSerializer).

Plivo stream protocol (verified 2026-11-30, plivo.com/docs/voice-agents/audio-streaming/
concepts/audio-streaming-reference):
- first message `{"event": "start", "start": {"callId", "streamId", "mediaFormat":
  {"encoding", "sampleRate"}, ...}, "extra_headers": "t=<token>"}`; the separator inside
  extra_headers is shown as `;` there and `,` on the XML page, so both are accepted;
- seen on real calls (2026-12-02): Plivo prefixes custom headers with `X-PH-` (the stream
  status callback carries `X-PH-t`), and `extra_headers` may arrive as a JSON object or a
  JSON string, so the token is looked up as `t` or `X-PH-t` in any of those forms;
- audio both ways is base64 in the stream's own format (`media` in, `playAudio` out).

We read `start` ourselves for the session token, then hand the socket to the pipeline.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket

log = logging.getLogger(__name__)
START_TIMEOUT_S = 10.0


@dataclass(frozen=True)
class StreamStart:
    call_id: str
    stream_id: str
    encoding: str
    sample_rate: int
    token: str | None


TOKEN_KEYS = ("t", "x-ph-t")


def parse_extra_headers(raw: Any) -> dict[str, str]:
    """Header names are lower-cased; values kept as sent."""
    if isinstance(raw, str) and raw.strip().startswith("{"):
        with contextlib.suppress(ValueError):
            raw = json.loads(raw)
    if isinstance(raw, dict):
        return {str(k).strip().lower(): str(v).strip() for k, v in raw.items()}
    out: dict[str, str] = {}
    # Real calls (2026-12-02) send `{X-PH-t=TOKEN}`: braces around key=value, not JSON.
    text = str(raw or "").strip()
    if text.startswith("{") and text.endswith("}"):
        text = text[1:-1]
    for part in text.replace(";", ",").split(","):
        key, sep, value = part.partition("=")
        if not sep:
            key, sep, value = part.partition(":")
        if sep and key.strip():
            out[key.strip().strip("\"' ").lower()] = value.strip().strip("\"' ")
    return out


def find_token(headers: dict[str, str]) -> str | None:
    for key in TOKEN_KEYS:
        if headers.get(key):
            return headers[key]
    return None


def describe(message: dict[str, Any]) -> dict[str, Any]:
    """The shape of a start message for logs: keys and header names, never values."""
    nested = message.get("start")
    start: dict[str, Any] = nested if isinstance(nested, dict) else {}
    raw = message.get("extra_headers", start.get("extra_headers"))
    return {
        "keys": sorted(message),
        "start_keys": sorted(start),
        "extra_headers_type": type(raw).__name__,
        "header_names": sorted(parse_extra_headers(raw)),
    }


def parse_start(message: dict[str, Any]) -> StreamStart | None:
    if message.get("event") != "start":
        return None
    start = message.get("start") or {}
    fmt = start.get("mediaFormat") or {}
    headers = parse_extra_headers(message.get("extra_headers") or start.get("extra_headers"))
    for key in ("extraHeaders", "extra_headers"):  # some payloads nest it differently
        if not headers and start.get(key):
            headers = parse_extra_headers(start.get(key))
    return StreamStart(
        call_id=str(start.get("callId") or ""),
        stream_id=str(start.get("streamId") or message.get("streamId") or ""),
        encoding=str(fmt.get("encoding") or ""),
        sample_rate=int(fmt.get("sampleRate") or 8000),
        token=find_token(headers),
    )


async def read_start(websocket: WebSocket) -> StreamStart | None:
    async def _wait() -> StreamStart | None:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("event") == "start":
                start = parse_start(msg)
                if start is not None and not start.token:
                    log.warning("plivo start event has no session token", extra=describe(msg))
                return start

    try:
        return await asyncio.wait_for(_wait(), timeout=START_TIMEOUT_S)
    except TimeoutError:
        return None
