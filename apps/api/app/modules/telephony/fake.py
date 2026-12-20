"""FakeProvider: accepts every dial and plays back a deterministic script of provider events,
chosen by the last digit of the called number, so campaigns can run end to end without
placing a real call.

| last digit | outcome |
|---|---|
| 0-5 | rings, answers, talks, completes |
| 6 | no answer |
| 7 | busy |
| 8 | fails after ringing (provider error) |
| 9 | dial request rejected (non-retryable) |
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from app.modules.telephony.base import (
    DialRequest,
    DialResult,
    ProviderCallStatus,
    ProviderError,
    RecordingStarted,
)


@dataclass(frozen=True)
class FakeEvent:
    status: str
    hangup_cause: str | None = None


SCRIPTS: dict[str, tuple[FakeEvent, ...]] = {
    "completed": (
        FakeEvent("ringing"),
        FakeEvent("answered"),
        FakeEvent("in_progress"),
        FakeEvent("completed", "NORMAL_CLEARING"),
    ),
    "no_answer": (FakeEvent("ringing"), FakeEvent("no_answer", "NO_ANSWER")),
    "busy": (FakeEvent("ringing"), FakeEvent("busy", "USER_BUSY")),
    "failed": (FakeEvent("ringing"), FakeEvent("failed", "CALL_REJECTED")),
}


def outcome_for(to_e164: str) -> str:
    digit = to_e164[-1:] if to_e164[-1:].isdigit() else "0"
    return {"6": "no_answer", "7": "busy", "8": "failed", "9": "rejected"}.get(digit, "completed")


def script_for(to_e164: str) -> tuple[FakeEvent, ...]:
    return SCRIPTS.get(outcome_for(to_e164), ())


@dataclass
class FakeProvider:
    """`on_dial` is called after each accepted dial (the worker schedules the scripted events
    with it). Tests leave it out and play events themselves; they may also set what
    `get_call` answers per provider call id."""

    on_dial: Callable[[DialRequest], None] | None = None
    name: str = "fake"
    dialled: list[DialRequest] = field(default_factory=list)
    hung_up: list[str] = field(default_factory=list)
    recordings: list[tuple[str, str]] = field(default_factory=list)  # (call id, callback url)
    transfers: list[tuple[str, str, str]] = field(default_factory=list)  # (call id, url, to)
    statuses: dict[str, ProviderCallStatus] = field(default_factory=dict)

    deleted_recordings: list[str] = field(default_factory=list)

    async def dial(self, request: DialRequest) -> DialResult:
        if outcome_for(request.to_e164) == "rejected":
            raise ProviderError("fake provider: number rejected", retryable=False)
        self.dialled.append(request)
        if self.on_dial is not None:
            self.on_dial(request)
        return DialResult(provider_call_id=f"fake-{request.call_id}")

    async def hangup(self, provider_call_id: str) -> None:
        self.hung_up.append(provider_call_id)

    async def get_call(self, provider_call_id: str) -> ProviderCallStatus:
        return self.statuses.get(provider_call_id, ProviderCallStatus(state="unknown"))

    async def start_recording(
        self, provider_call_id: str, *, callback_url: str, max_seconds: int
    ) -> RecordingStarted:
        self.recordings.append((provider_call_id, callback_url))
        return RecordingStarted(provider_recording_id=f"rec-{provider_call_id}")

    async def delete_recording(self, provider_recording_id: str) -> None:
        self.deleted_recordings.append(provider_recording_id)

    async def transfer(self, provider_call_id: str, *, xml_url: str, to_e164: str) -> None:
        self.transfers.append((provider_call_id, xml_url, to_e164))
