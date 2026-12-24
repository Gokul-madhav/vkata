"""Call recordings: start with the provider, copy the file into our S3 bucket (ADR 0002 #11).

- Started with Plivo's Record API once the call is answered (worker task), callback to our
  signed `recording` URL. The callback marks the row `pending`; the copy task downloads the
  file and stores it at `recordings/{org}/{call}/{recording}.mp3`, retrying with backoff, and
  marks it `failed` after RECORDING_FETCH_ATTEMPTS. The call's status never depends on it.
- Plivo recording URLs are public by default; with "HTTP Auth on recordings" they need Basic
  auth (Auth ID / Auth Token). We send those credentials **only** to plivo.com hosts, and only
  download from an allow-list of hosts over HTTPS (the URL comes from a callback).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlparse, urlunparse

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.storage import ObjectStorage
from app.core.settings import ApiSettings
from app.modules.calls.models import Call, Recording
from app.modules.telephony.base import ProviderError, TelephonyProvider
from app.modules.telephony.callbacks import callback_url

log = logging.getLogger(__name__)
ALLOWED_HOST_SUFFIXES = ("plivo.com", "amazonaws.com")
BACKOFF_S = (30, 60, 120, 300, 600)
PURGE_RECORDINGS = "telephony.purge_recordings"

FetchResult = Literal["stored", "retry", "failed", "skipped"]


async def start_recording(
    s: AsyncSession,
    settings: ApiSettings,
    provider: TelephonyProvider,
    call_id: uuid.UUID,
) -> uuid.UUID | None:
    """Ask the provider to record a live call. Idempotent: one recording per call."""
    call = await s.get(Call, call_id)
    if call is None or call.provider_call_id is None:
        return None
    if call.status not in ("answered", "in_progress") or call.to_e164 is None:  # None: erased
        return None
    existing = await s.scalar(select(Recording.id).where(Recording.call_id == call.id))
    if existing is not None:
        return None
    # Rows and callback URLs follow the provider that placed the call.
    url = callback_url(settings, call.provider, "recording", call.organization_id, call.id)
    started = await provider.start_recording(
        call.provider_call_id, callback_url=url, max_seconds=settings.recording_max_s
    )
    if started.provider_recording_id is None:
        log.info(
            "recording started; its id comes with the callback", extra={"call_id": str(call.id)}
        )
        return None
    stmt = (
        insert(Recording)
        .values(
            id=uuid.uuid4(),
            organization_id=call.organization_id,
            call_id=call.id,
            provider=call.provider,
            provider_recording_id=started.provider_recording_id,
            status="recording",
        )
        .on_conflict_do_nothing(index_elements=["provider", "provider_recording_id"])
        .returning(Recording.id)
    )
    return (await s.execute(stmt)).scalar_one_or_none()


def safe_source(url: str) -> str | None:
    """The URL to download from, or None if it isn't a provider storage host."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not any(
        host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_HOST_SUFFIXES
    ):
        return None
    return urlunparse(parsed._replace(scheme="https"))  # never fetch over plain HTTP


def object_key(rec: Recording) -> str:
    return (
        f"recordings/{rec.organization_id}/{rec.call_id}/"
        f"{rec.provider_recording_id}.{rec.file_format}"
    )


async def _download(
    client: httpx.AsyncClient, settings: ApiSettings, url: str
) -> tuple[bytes, str]:
    """GET with redirects followed by hand (at most 3), each hop re-checked against the host
    allow-list; Plivo credentials only ever go to plivo.com."""
    limit = settings.recording_max_mb * 1024 * 1024
    for _ in range(4):
        host = (urlparse(url).hostname or "").lower()
        auth = None
        if (host == "plivo.com" or host.endswith(".plivo.com")) and settings.plivo_auth_id:
            auth = httpx.BasicAuth(
                settings.plivo_auth_id, settings.plivo_auth_token.get_secret_value()
            )
        async with client.stream("GET", url, auth=auth, follow_redirects=False) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                nxt = safe_source(str(resp.url.join(resp.headers.get("location", ""))))
                if nxt is None:
                    raise ProviderError("recording redirected to a host that is not allowed")
                url = nxt
                continue
            if resp.status_code != 200:
                raise ProviderError(f"recording download HTTP {resp.status_code}")
            chunks, size = [], 0
            async for chunk in resp.aiter_bytes():
                size += len(chunk)
                if size > limit:
                    raise ProviderError("recording larger than RECORDING_MAX_MB")
                chunks.append(chunk)
            return b"".join(chunks), resp.headers.get("content-type", "audio/mpeg")
    raise ProviderError("too many redirects for the recording")


async def fetch_recording(  # noqa: PLR0911  (one return per outcome)
    s: AsyncSession,
    settings: ApiSettings,
    storage: ObjectStorage,
    client: httpx.AsyncClient,
    recording_id: uuid.UUID,
) -> FetchResult:
    """Copy one recording into S3. Caller commits; on "retry" it schedules another attempt."""
    rec = await s.get(Recording, recording_id, with_for_update=True)
    if rec is None or rec.status not in ("pending", "failed"):
        return "skipped"
    rec.attempts += 1
    source = safe_source(rec.source_url or "")
    if source is None:
        rec.status, rec.last_error = "failed", "recording URL is not a provider storage host"
        return "failed"
    try:
        data, content_type = await _download(client, settings, source)
        key = object_key(rec)
        await asyncio.to_thread(storage.put_bytes, key, data, content_type)
    except (httpx.HTTPError, ProviderError, OSError) as e:
        rec.last_error = f"{type(e).__name__}: {e}"[:300]
        if rec.attempts >= settings.recording_fetch_attempts:
            rec.status = "failed"
            log.warning("recording copy gave up", extra={"recording_id": str(rec.id)})
            return "failed"
        return "retry"
    except Exception as e:  # storage errors (botocore) and anything else: retry, then fail
        rec.last_error = f"{type(e).__name__}"[:300]
        if rec.attempts >= settings.recording_fetch_attempts:
            rec.status = "failed"
            return "failed"
        return "retry"
    rec.s3_key, rec.size_bytes = key, len(data)
    rec.status, rec.last_error, rec.stored_at = "stored", None, datetime.now(UTC)
    return "stored"


def backoff_s(attempts: int) -> int:
    return BACKOFF_S[min(max(attempts - 1, 0), len(BACKOFF_S) - 1)]


async def purge_recording(
    s: AsyncSession,
    storage: ObjectStorage,
    recording_id: uuid.UUID,
    provider: TelephonyProvider | None = None,
) -> bool:
    """Delete the stored file of a recording marked `deleted` (DPDP erasure), and the phone
    company's copy when `provider` is given. Caller commits. Raises on errors so it is tried
    again (the task's retry, then every hour in retention.py until both copies are gone)."""
    rec = await s.get(Recording, recording_id, with_for_update=True)
    if rec is None or rec.status != "deleted":
        return False
    if rec.files_deleted_at is not None:
        return False
    had_file = bool(rec.s3_key)
    if provider is not None and rec.provider == provider.name:
        await provider.delete_recording(rec.provider_recording_id)
    if rec.s3_key:
        await asyncio.to_thread(storage.delete, rec.s3_key)
        rec.s3_key, rec.size_bytes = None, None
    if provider is not None and rec.provider == provider.name:
        rec.files_deleted_at = datetime.now(UTC)
    return had_file
