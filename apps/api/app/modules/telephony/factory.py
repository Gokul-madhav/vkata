"""Which telephony provider serves a call (ADR 0002 #10).

One provider per deployment for now (TELEPHONY_PROVIDER); the call row stores the provider's
name so webhooks, reconciliation and a later per-number provider choice stay correct.

`DIAL_ALLOWLIST` wraps every provider: when set, only those numbers are dialled. A real
provider outside staging/production refuses to dial without it (fail closed), so local work
can only ring the developer's own verified test numbers. A test call to one of the org's
approved test numbers (added in the app with the person's agreement) also passes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.settings import ApiSettings
from app.modules.telephony.base import (
    DialRequest,
    DialResult,
    ProviderCallStatus,
    ProviderError,
    RecordingStarted,
    TelephonyProvider,
)
from app.modules.telephony.fake import FakeProvider
from app.modules.telephony.plivo.provider import PlivoProvider


@dataclass
class AllowlistedProvider:
    inner: TelephonyProvider
    allowlist: frozenset[str]
    require: bool  # refuse every dial when the list is empty
    name: str = field(init=False)

    def __post_init__(self) -> None:
        self.name = self.inner.name

    async def dial(self, request: DialRequest) -> DialResult:
        if request.approved_test_number:
            return await self.inner.dial(request)
        if self.require and not self.allowlist:
            raise ProviderError("DIAL_ALLOWLIST is empty: real dialling is disabled locally")
        if self.allowlist and request.to_e164 not in self.allowlist:
            raise ProviderError("number is not in DIAL_ALLOWLIST")
        return await self.inner.dial(request)

    async def hangup(self, provider_call_id: str) -> None:
        await self.inner.hangup(provider_call_id)

    async def get_call(self, provider_call_id: str) -> ProviderCallStatus:
        return await self.inner.get_call(provider_call_id)

    async def start_recording(
        self, provider_call_id: str, *, callback_url: str, max_seconds: int
    ) -> RecordingStarted:
        return await self.inner.start_recording(
            provider_call_id, callback_url=callback_url, max_seconds=max_seconds
        )

    async def delete_recording(self, provider_recording_id: str) -> None:
        await self.inner.delete_recording(provider_recording_id)

    async def transfer(self, provider_call_id: str, *, xml_url: str, to_e164: str) -> None:
        if self.require and not self.allowlist:
            raise ProviderError("DIAL_ALLOWLIST is empty: real dialling is disabled locally")
        if self.allowlist and to_e164 not in self.allowlist:
            raise ProviderError("transfer number is not in DIAL_ALLOWLIST")
        await self.inner.transfer(provider_call_id, xml_url=xml_url, to_e164=to_e164)


def create_provider(
    settings: ApiSettings, *, on_fake_dial: Callable[[DialRequest], None] | None = None
) -> TelephonyProvider:
    inner: TelephonyProvider
    if settings.telephony_provider == "plivo":
        inner = PlivoProvider(settings)
    else:
        inner = FakeProvider(on_dial=on_fake_dial)
    if not settings.dial_guard_on:
        return inner
    return AllowlistedProvider(inner, settings.dial_allowlist_set, settings.dial_guard_required)
