"""Telephony provider interface (master prompt section 5G, docs/telephony.md, ADR 0002).

Implementations: `PlivoProvider` (real) and `FakeProvider` (tests/local only). The interface
has no Plivo types, so a second India provider or SIP can be added later. Provider-specific
HTTP handling (Answer XML, webhook parsing, signatures) lives next to each implementation and
is reached through the telephony router.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol


@dataclass(frozen=True)
class DialRequest:
    call_id: uuid.UUID
    organization_id: uuid.UUID
    to_e164: str
    from_e164: str
    idempotency_key: str
    time_limit_s: int = 3600  # hard stop at the provider
    ring_timeout_s: int = 30
    # A test call to a saved test number or whose caller confirmed the person agreed, or an
    # instant lead's call (the lead ticked consent): the local dial guard lets it through like
    # a DIAL_ALLOWLIST number. Never set for ordinary campaigns.
    approved_test_number: bool = False


@dataclass(frozen=True)
class DialResult:
    # Plivo only returns a request id at dial time; the call id arrives with the first callback.
    provider_call_id: str | None = None
    provider_request_id: str | None = None


class ProviderError(Exception):
    """The provider refused or failed a request.

    - `retryable`: about the provider (rate limit, outage); the retry policy may try again.
    - `ambiguous`: we can't tell whether the provider accepted the dial (timeout after the
      request was sent). The call must never be dialled again: it waits for callbacks and the
      reconciler instead.
    """

    def __init__(self, message: str, *, retryable: bool = False, ambiguous: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.ambiguous = ambiguous


@dataclass(frozen=True)
class ProviderCallStatus:
    """What the provider says about a call right now (reconciliation)."""

    state: Literal["live", "ended", "unknown"]
    target_status: str | None = None  # our terminal status, when ended
    answered: bool = False
    hangup_cause: str | None = None
    hangup_source: str | None = None
    duration_s: int | None = None
    billed_duration_s: int | None = None
    cost: Decimal | None = None
    ended_at: datetime | None = None


@dataclass(frozen=True)
class RecordingStarted:
    provider_recording_id: str | None  # None: the provider names it in the callback
    url: str | None = None


class TelephonyProvider(Protocol):
    name: str

    async def dial(self, request: DialRequest) -> DialResult: ...

    async def hangup(self, provider_call_id: str) -> None: ...

    async def get_call(self, provider_call_id: str) -> ProviderCallStatus: ...

    async def start_recording(
        self, provider_call_id: str, *, callback_url: str, max_seconds: int
    ) -> RecordingStarted: ...

    async def delete_recording(self, provider_recording_id: str) -> None:
        """Delete the provider's own copy. Already gone is fine."""
        ...

    async def transfer(self, provider_call_id: str, *, xml_url: str, to_e164: str) -> None:
        """Move the live call to new XML (a <Dial> to `to_e164`); `to_e164` is passed only so
        the local allow-list can check it."""
        ...
