"""Client for the api's internal endpoints (docs/api-contract.md "Internal endpoints").

Each request carries a fresh service JWT (HS256, `aud=vkata:internal`, `iss=vkata-voice-engine`,
60 s lifetime) naming the organization the call belongs to. The api re-checks every id under
that organization, so a bug here can't read another tenant's agent.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import httpx
import jwt

from voice_engine.settings import VoiceSettings

AUDIENCE = "vkata:internal"
ISSUER = "vkata-voice-engine"
TOKEN_LIFETIME_S = 60


class ApiClientError(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def service_token(
    secret: str,
    organization_id: uuid.UUID,
    *,
    call_id: uuid.UUID | None = None,
    now: float | None = None,
) -> str:
    issued = int(now if now is not None else time.time())
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "voice-engine",
        "org": str(organization_id),
        "iat": issued,
        "exp": issued + TOKEN_LIFETIME_S,
        "jti": uuid.uuid4().hex,
    }
    if call_id is not None:
        claims["call"] = str(call_id)  # Phase 6: pins the token to one call's endpoints
    return jwt.encode(claims, secret, algorithm="HS256")


SESSION_RETRY_DELAY_S = 0.3


class InternalApiClient:
    def __init__(self, settings: VoiceSettings, client: httpx.AsyncClient | None = None) -> None:
        self._secret = settings.internal_service_secret.get_secret_value()
        self._client = client or httpx.AsyncClient(
            base_url=settings.api_internal_url, timeout=settings.api_timeout_s
        )
        self._session_timeout_s = settings.api_session_timeout_s

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _call(
        self,
        method: str,
        path: str,
        organization_id: uuid.UUID,
        body: dict[str, Any] | None = None,
        *,
        call_id: uuid.UUID | None = None,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        token = service_token(self._secret, organization_id, call_id=call_id)
        headers = {"Authorization": f"Bearer {token}"}
        extra: dict[str, Any] = {"timeout": timeout_s} if timeout_s is not None else {}
        try:
            resp = await self._client.request(method, path, json=body, headers=headers, **extra)
        except httpx.HTTPError as e:
            raise ApiClientError(f"api unreachable ({type(e).__name__})") from e
        if resp.status_code != 200:
            raise ApiClientError(f"api returned HTTP {resp.status_code}", resp.status_code)
        data: dict[str, Any] = resp.json()
        return data

    async def agent_config(
        self, organization_id: uuid.UUID, agent_version_id: uuid.UUID
    ) -> dict[str, Any]:
        """Called once at call start (the api serves it from its Redis cache)."""
        return await self._call(
            "GET", f"/internal/v1/agent-versions/{agent_version_id}/config", organization_id
        )

    async def retrieve(
        self, organization_id: uuid.UUID, agent_version_id: uuid.UUID, query: str, k: int = 4
    ) -> list[dict[str, Any]]:
        """The knowledge tool. Returns [] on failure: a call must never stall on retrieval."""
        try:
            data = await self._call(
                "POST",
                f"/internal/v1/agent-versions/{agent_version_id}/retrieve",
                organization_id,
                {"query": query, "k": k},
            )
        except ApiClientError:
            return []
        items: list[dict[str, Any]] = data.get("items", [])
        return items

    async def open_voice_session(
        self, token: str, *, stream_id: str | None, provider_call_id: str | None
    ) -> dict[str, Any]:
        """Phase 5: the per-call token from the Stream's extraHeaders is the credential.

        If this fails the call is hung up, so it gets its own long timeout
        (`API_SESSION_TIMEOUT_S`), and one retry when the request never reached the api (a
        connection error). A request that did reach it is not retried: the api may already have
        moved the call to in_progress."""
        body = {"token": token, "stream_id": stream_id, "provider_call_id": provider_call_id}
        for attempt in range(2):
            try:
                resp = await self._client.post(
                    "/internal/v1/voice-sessions", json=body, timeout=self._session_timeout_s
                )
                break
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:  # never reached the api
                if attempt == 0:
                    await asyncio.sleep(SESSION_RETRY_DELAY_S)
                    continue
                raise ApiClientError(f"api unreachable ({type(e).__name__})") from e
            except httpx.HTTPError as e:
                raise ApiClientError(f"api unreachable ({type(e).__name__})") from e
        if resp.status_code != 200:
            raise ApiClientError(f"api returned HTTP {resp.status_code}", resp.status_code)
        data: dict[str, Any] = resp.json()
        return data

    # ---- Phase 6: browser test sessions ----

    async def claim_test_session(self, ticket: str) -> dict[str, Any]:
        """The ticket is the credential (single use, minted for a signed-in manager)."""
        try:
            resp = await self._client.post(
                "/internal/v1/test-sessions/claim", json={"ticket": ticket}
            )
        except httpx.HTTPError as e:
            raise ApiClientError(f"api unreachable ({type(e).__name__})") from e
        if resp.status_code != 200:
            raise ApiClientError(f"api returned HTTP {resp.status_code}", resp.status_code)
        data: dict[str, Any] = resp.json()
        return data

    async def test_retrieve(
        self,
        organization_id: uuid.UUID,
        agent_id: uuid.UUID,
        query: str,
        also: str = "",
        k: int = 4,
    ) -> list[dict[str, Any]]:
        try:
            data = await self._call(
                "POST",
                f"/internal/v1/agents/{agent_id}/test-retrieve",
                organization_id,
                {"query": query, "also": also, "k": k},
            )
        except ApiClientError:
            return []
        items: list[dict[str, Any]] = data.get("items", [])
        return items

    async def test_usage(
        self,
        organization_id: uuid.UUID,
        test_id: str,
        usage: dict[str, Any],
        sources: dict[str, str],
    ) -> None:
        """What a browser test used, so its credits are charged (once per test id)."""
        await self._call(
            "POST",
            "/internal/v1/test-usage",
            organization_id,
            {"test_id": test_id, "usage": usage, "sources": sources},
        )

    async def test_slots(self, organization_id: uuid.UUID, date: str) -> dict[str, Any]:
        """Free times in the live calendar, for a browser test (nothing is booked)."""
        return await self._call(
            "POST", "/internal/v1/calendar/test-slots", organization_id, {"date": date}
        )


class CallApi:
    """The call-scoped endpoints (`/internal/v1/calls/{id}/...`) for one live call. Tokens
    carry the org and the call, so this client can only touch its own call."""

    def __init__(
        self, client: InternalApiClient, organization_id: uuid.UUID, call_id: uuid.UUID
    ) -> None:
        self._api = client
        self.organization_id = organization_id
        self.call_id = call_id

    async def post(
        self, suffix: str, body: dict[str, Any], *, timeout_s: float | None = None
    ) -> dict[str, Any]:
        return await self._api._call(
            "POST",
            f"/internal/v1/calls/{self.call_id}/{suffix}",
            self.organization_id,
            body,
            call_id=self.call_id,
            timeout_s=timeout_s,
        )

    async def event(self, kind: str, detail: str = "") -> None:
        await self.post("events", {"type": kind, "detail": detail[:300]})

    async def segments(self, items: list[dict[str, Any]]) -> None:
        await self.post("transcript-segments", {"segments": items})

    async def turns(self, items: list[dict[str, Any]]) -> None:
        await self.post("turn-metrics", {"turns": items})

    async def completed(
        self, end_reason: str, usage: dict[str, Any], sources: dict[str, str]
    ) -> None:
        await self.post("completed", {"end_reason": end_reason, "usage": usage, "sources": sources})
