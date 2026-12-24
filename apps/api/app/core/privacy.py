"""Phone numbers and email addresses never leave in logs or error reports.

Code already avoids logging them, but an error text can still carry one: a database error names
the row it failed on. `scrub` is applied to every log line and to every Sentry event.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import sentry_sdk

# +919876543210 / a bare Indian mobile / name@example.com. Not longer digit runs (ids, times).
_PHONE = re.compile(r"\+\d{8,15}(?!\d)|(?<![\w.\-])(?:91)?[6-9]\d{9}(?![\w\-]|\.\d)")
_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
_LEAD_KEY = re.compile(r"(/api/v1/leads/|/book/cancel/)[^/?\s\"]+")


def scrub(text: str) -> str:
    text = _LEAD_KEY.sub(r"\1[key]", text)
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))


def _scrub_all(value: Any) -> Any:
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, dict):
        return {k: _scrub_all(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub_all(v) for v in value]
    return value


def scrub_event(event: Any, _hint: Any = None) -> Any:
    """Sentry event: also without query strings (callback signatures, booking details), cookies
    and headers."""
    request = event.get("request")
    if isinstance(request, dict):
        for key in ("query_string", "cookies", "headers", "data"):
            request.pop(key, None)
    return _scrub_all(event)


class _Scrubbed(logging.Formatter):
    def __init__(self, inner: logging.Formatter) -> None:
        super().__init__()
        self.inner = inner

    def format(self, record: logging.LogRecord) -> str:
        return scrub(self.inner.format(record))


def protect() -> None:
    """Call after `configure_logging` and `init_sentry` (api and worker)."""
    for handler in logging.getLogger().handlers:
        if handler.formatter is not None and not isinstance(handler.formatter, _Scrubbed):
            handler.setFormatter(_Scrubbed(handler.formatter))
    sentry_sdk.get_global_scope().add_event_processor(scrub_event)
