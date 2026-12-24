"""PlivoProvider: Plivo's Voice REST API over httpx (verified 2026-11-30, ADR 0002 #1, #7-#9).

- Make a call: POST /v1/Account/{auth_id}/Call/ -> {"message": "call fired", "request_uuid",
  "api_id"}. No idempotency key exists, so ours is enforced before the request (the call row
  is `initiating` and is never dialled twice) and the callback URLs carry our call id.
- Errors: 429 = API rate limit (blocked, not queued); 403 "Concurrency Limit Breached" = account
  or series concurrency; 400 = bad request / India number rules.
- Hang up: DELETE .../Call/{call_uuid}/ (204), also cancels a queued call.
- Live call: GET .../Call/{call_uuid}/?status=live; ended call (CDR): GET .../Call/{call_uuid}/
  with hangup_cause_name, bill_duration, total_amount, answer_time, hangup_source.
- Record: POST .../Call/{call_uuid}/Record/ {time_limit, file_format, callback_url,
  callback_method} -> {"recording_id", "url"}.

The 404 behaviour of the two GETs is not documented; 404 is read as "not found here".
"""

from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.core.settings import ApiSettings
from app.modules.telephony.base import (
    DialRequest,
    DialResult,
    ProviderCallStatus,
    ProviderError,
    RecordingStarted,
)
from app.modules.telephony.callbacks import callback_url
from app.modules.telephony.plivo.events import hangup_status, provider_time

log = logging.getLogger(__name__)
NAME = "plivo"


def _error_text(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:200]
    if isinstance(body, dict):
        return str(body.get("error") or body.get("message") or body)[:200]
    return str(body)[:200]


def _int(value: Any) -> int | None:
    try:
        return int(float(value)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


class PlivoProvider:
    name = NAME

    def __init__(self, settings: ApiSettings, client: httpx.AsyncClient | None = None) -> None:
        if not settings.plivo_auth_id or not settings.plivo_auth_token.get_secret_value():
            raise RuntimeError("PLIVO_AUTH_ID and PLIVO_AUTH_TOKEN must be set")
        if not settings.public_api_url:
            raise RuntimeError("PUBLIC_API_URL must be set for Plivo callbacks")
        self.settings = settings
        self._client = client or httpx.AsyncClient(timeout=settings.plivo_timeout_s)
        self._base = f"{settings.plivo_api_base.rstrip('/')}/Account/{settings.plivo_auth_id}"
        self._auth = httpx.BasicAuth(
            settings.plivo_auth_id, settings.plivo_auth_token.get_secret_value()
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return await self._client.request(method, f"{self._base}{path}", auth=self._auth, **kwargs)

    async def dial(self, request: DialRequest) -> DialResult:
        org, call = request.organization_id, request.call_id

        def url(kind: str) -> str:
            return callback_url(self.settings, NAME, kind, org, call)

        body = {
            "from": request.from_e164,
            "to": request.to_e164,
            "answer_url": url("answer"),
            "answer_method": "POST",
            "ring_url": url("ring"),
            "ring_method": "POST",
            "hangup_url": url("hangup"),
            "hangup_method": "POST",
            "time_limit": request.time_limit_s,
            "ring_timeout": request.ring_timeout_s,
        }
        try:
            resp = await self._request("POST", "/Call/", json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            # Never reached Plivo: safe to try again later.
            raise ProviderError(f"plivo unreachable ({type(e).__name__})", retryable=True) from e
        except httpx.HTTPError as e:
            # Sent, but no answer: Plivo may have placed the call.
            raise ProviderError(
                f"plivo dial outcome unknown ({type(e).__name__})", ambiguous=True
            ) from e
        if resp.status_code in (200, 201, 202):
            data = resp.json()
            return DialResult(provider_request_id=str(data.get("request_uuid") or "") or None)
        text = _error_text(resp)
        if resp.status_code == 429 or (resp.status_code == 403 and "oncurrency" in text):
            raise ProviderError(f"plivo {resp.status_code}: {text}", retryable=True)
        if resp.status_code >= 500:
            raise ProviderError(f"plivo {resp.status_code}: {text}", ambiguous=True)
        raise ProviderError(f"plivo {resp.status_code}: {text}")

    async def hangup(self, provider_call_id: str) -> None:
        try:
            resp = await self._request("DELETE", f"/Call/{provider_call_id}/")
        except httpx.HTTPError as e:
            raise ProviderError(f"plivo hangup failed ({type(e).__name__})", retryable=True) from e
        if resp.status_code not in (200, 202, 204, 404):
            raise ProviderError(f"plivo hangup {resp.status_code}: {_error_text(resp)}")

    async def transfer(self, provider_call_id: str, *, xml_url: str, to_e164: str) -> None:
        """Transfer a Call (plivo.com/docs/voice/api/call/transfer-a-call, read 2026-12-01):
        POST /Call/{uuid}/ with legs=aleg and aleg_url; success body message "call
        transferred". UNVERIFIED: the success status code and what happens to the running
        bidirectional <Stream> (ADR 0008 T1); we expect XML execution to move to aleg_url."""
        body = {"legs": "aleg", "aleg_url": xml_url, "aleg_method": "POST"}
        try:
            resp = await self._request("POST", f"/Call/{provider_call_id}/", json=body)
        except httpx.HTTPError as e:
            raise ProviderError(f"plivo transfer failed ({type(e).__name__})") from e
        if resp.status_code not in (200, 202, 204):
            raise ProviderError(f"plivo transfer {resp.status_code}: {_error_text(resp)}")

    async def get_call(self, provider_call_id: str) -> ProviderCallStatus:
        try:
            live = await self._request(
                "GET", f"/Call/{provider_call_id}/", params={"status": "live"}
            )
            if live.status_code == 200 and live.json().get("call_status"):
                return ProviderCallStatus(state="live")
            cdr = await self._request("GET", f"/Call/{provider_call_id}/")
        except httpx.HTTPError as e:
            raise ProviderError(f"plivo lookup failed ({type(e).__name__})", retryable=True) from e
        if cdr.status_code == 404:
            return ProviderCallStatus(state="unknown")
        if cdr.status_code != 200:
            raise ProviderError(
                f"plivo lookup {cdr.status_code}: {_error_text(cdr)}", retryable=True
            )
        data = cdr.json()
        cause = data.get("hangup_cause_name") or None
        billed = _int(data.get("bill_duration") or data.get("billed_duration"))
        answered = bool(data.get("answer_time")) or bool(billed)
        try:
            cost = Decimal(str(data["total_amount"])) if data.get("total_amount") else None
        except InvalidOperation:
            cost = None
        return ProviderCallStatus(
            state="ended",
            target_status=hangup_status(None, cause, answered=answered),
            answered=answered,
            hangup_cause=cause,
            hangup_source=data.get("hangup_source") or None,
            duration_s=_int(data.get("call_duration")),
            billed_duration_s=billed,
            cost=cost,
            ended_at=provider_time(data.get("end_time")),
        )

    async def delete_recording(self, provider_recording_id: str) -> None:
        try:
            resp = await self._request("DELETE", f"/Recording/{provider_recording_id}/")
        except httpx.HTTPError as e:
            raise ProviderError(
                f"plivo delete recording failed ({type(e).__name__})", retryable=True
            ) from e
        if resp.status_code not in (200, 202, 204, 404):
            raise ProviderError(
                f"plivo delete recording {resp.status_code}: {_error_text(resp)}",
                retryable=resp.status_code == 429 or resp.status_code >= 500,
            )

    async def start_recording(
        self, provider_call_id: str, *, callback_url: str, max_seconds: int
    ) -> RecordingStarted:
        try:
            resp = await self._request(
                "POST",
                f"/Call/{provider_call_id}/Record/",
                json={
                    "time_limit": max_seconds,
                    "file_format": "mp3",
                    "callback_url": callback_url,
                    "callback_method": "POST",
                },
            )
        except httpx.HTTPError as e:
            raise ProviderError(f"plivo record failed ({type(e).__name__})", retryable=True) from e
        if resp.status_code not in (200, 201, 202):
            raise ProviderError(
                f"plivo record {resp.status_code}: {_error_text(resp)}",
                retryable=resp.status_code in (429,) or resp.status_code >= 500,
            )
        data = resp.json()
        # A real call (2026-12-02) answered 200 without a recording_id: the recording is
        # running and its callback carries the id, which creates the row (upsert_recording).
        rec_id = str(data.get("recording_id") or "") or None
        return RecordingStarted(provider_recording_id=rec_id, url=data.get("url") or None)
