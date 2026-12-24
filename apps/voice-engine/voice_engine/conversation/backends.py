"""Side effects of a session: through the api for a phone call, or back to the browser page
for a test session (nothing stored)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from voice_engine.api_client import CallApi
from voice_engine.conversation.reporting import Usage
from voice_engine.conversation.tools import TransferResult


class CallToolBackend:
    """Tools on a real call: tenant- and call-scoped by the CallApi token."""

    def __init__(self, api: CallApi, timeout_s: float) -> None:
        self._api = api
        self._timeout = timeout_s

    async def retrieve(self, query: str, also: str) -> list[dict[str, Any]]:
        body = {"query": query, "also": also, "k": 4}
        data = await self._api.post("tools/retrieve-knowledge", body, timeout_s=self._timeout)
        items: list[dict[str, Any]] = data.get("items", [])
        return items

    async def send_information(self, details: str) -> None:
        await self._api.post(
            "tools/send-information", {"details": details}, timeout_s=self._timeout
        )

    async def check_slots(self, date: str) -> dict[str, Any]:
        return await self._api.post("tools/check-slots", {"date": date}, timeout_s=self._timeout)

    async def book_slot(self, date: str, time: str, name: str, details: str) -> dict[str, Any]:
        return await self._api.post(
            "tools/book-slot",
            {"date": date, "time": time, "name": name, "details": details},
            timeout_s=self._timeout,
        )

    async def record_opt_out(self) -> None:
        await self._api.post("tools/record-opt-out", {}, timeout_s=self._timeout)

    async def transfer(self, reason: str) -> TransferResult:
        data = await self._api.post(
            "tools/transfer-to-human", {"reason": reason}, timeout_s=self._timeout
        )
        return TransferResult(bool(data.get("transferred")), str(data.get("message") or ""))


class CallSink:
    def __init__(self, api: CallApi) -> None:
        self._api = api

    async def segments(self, items: list[dict[str, Any]]) -> None:
        await self._api.segments(items)

    async def turns(self, items: list[dict[str, Any]]) -> None:
        await self._api.turns(items)


class NullSink:
    """Browser test: the page already got every segment live; nothing is stored."""

    async def segments(self, items: list[dict[str, Any]]) -> None:
        return None

    async def turns(self, items: list[dict[str, Any]]) -> None:
        return None


def usage_dict(usage: Usage) -> dict[str, Any]:
    return asdict(usage)
