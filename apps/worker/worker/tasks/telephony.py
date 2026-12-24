"""Telephony tasks (Phase 5, ADR 0002). The logic is api code; these wrappers give it an event
loop, a database connection as `app_user` (tenant from the task arguments) and a provider.

- telephony.process_webhook: apply one stored provider callback, then enqueue follow-ups.
- telephony.start_recording: start Plivo recording on an answered call.
- telephony.fetch_recording: copy a finished recording into S3 (retries with backoff).
- telephony.retention (beat, hourly): delete recordings and transcripts past their days, copies
  of erased recordings that are left, and contact files that are no longer needed.
- telephony.purge_recordings: delete stored files after a DPDP erasure.
- telephony.reconcile: beat, every 60 s: settle calls with no provider news.
- telephony.repair: beat, every 5 min: redo work whose task message was lost (unprocessed
  callbacks, recordings never copied, calls in flight without a slot). See repair.py.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
from celery import Task
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.common.storage import ObjectStorage
from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.session import create_engine, create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.calls.models import Recording
from app.modules.contacts.import_files import delete_files
from app.modules.organizations.models import Organization
from app.modules.telephony.base import ProviderError, TelephonyProvider
from app.modules.telephony.processing import FollowUp, process_webhook
from app.modules.telephony.reconcile import reconcile_once
from app.modules.telephony.recordings import (
    backoff_s,
    fetch_recording,
    purge_recording,
    start_recording,
)
from app.modules.telephony.repair import (
    RepairStats,
    repair_webhook,
    stale_imports,
    stale_recordings_and_orphans,
    unprocessed_webhooks,
)
from app.modules.telephony.retention import delete_old
from worker.celery_app import celery_app
from worker.tasks.campaigns import close_provider, provider_for

log = logging.getLogger(__name__)


def make_provider(settings: ApiSettings) -> TelephonyProvider:
    return provider_for(settings)


@asynccontextmanager
async def database(settings: ApiSettings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_engine(settings, pooled=False)
    try:
        yield create_sessionmaker(engine)
    finally:
        await engine.dispose()


def enqueue(follow: list[FollowUp]) -> None:
    for f in follow:
        celery_app.send_task(f.task, args=list(f.args))


# ---------- webhooks ----------


async def run_process_webhook(settings: ApiSettings, organization_id: str, event_id: str) -> int:
    async with database(settings) as sm, sm() as s:
        await set_tenant(s, org_id=uuid.UUID(organization_id))
        follow = await process_webhook(s, settings, uuid.UUID(event_id))
        await s.commit()
    enqueue(follow)
    return len(follow)


@celery_app.task(
    name="telephony.process_webhook",
    bind=True,
    acks_late=True,
    max_retries=5,
    soft_time_limit=30,
    time_limit=45,
)
def process_webhook_task(self: Task[Any, Any], organization_id: str, event_id: str) -> int:
    # Idempotent (a processed row is skipped), so a database blip is simply tried again; if
    # every retry fails, telephony.repair picks the row up later.
    try:
        return asyncio.run(run_process_webhook(ApiSettings(), organization_id, event_id))
    except Exception as e:
        raise self.retry(countdown=min(5 * 2**self.request.retries, 120)) from e


# ---------- recordings ----------


async def run_start_recording(settings: ApiSettings, organization_id: str, call_id: str) -> bool:
    provider = make_provider(settings)
    try:
        async with database(settings) as sm, sm() as s:
            await set_tenant(s, org_id=uuid.UUID(organization_id))
            rec = await start_recording(s, settings, provider, uuid.UUID(call_id))
            await s.commit()
            return rec is not None
    finally:
        await close_provider(provider)


@celery_app.task(
    name="telephony.start_recording",
    bind=True,
    acks_late=True,
    max_retries=3,
    soft_time_limit=30,
    time_limit=45,
)
def start_recording_task(self: Task[Any, Any], organization_id: str, call_id: str) -> bool:
    try:
        return asyncio.run(run_start_recording(ApiSettings(), organization_id, call_id))
    except ProviderError as e:
        if e.retryable:
            raise self.retry(countdown=2) from e
        log.warning("recording could not be started", extra={"error": str(e)[:200]})
        return False


async def run_fetch_recording(
    settings: ApiSettings, organization_id: str, recording_id: str
) -> tuple[str, int]:
    storage = ObjectStorage.from_settings(settings)
    async with (
        database(settings) as sm,
        sm() as s,
        httpx.AsyncClient(timeout=60) as client,
    ):
        await set_tenant(s, org_id=uuid.UUID(organization_id))
        result = await fetch_recording(s, settings, storage, client, uuid.UUID(recording_id))
        rec = await s.get(Recording, uuid.UUID(recording_id))
        attempts = rec.attempts if rec else 0
        await s.commit()
    return result, attempts


@celery_app.task(
    name="telephony.fetch_recording",
    bind=True,
    acks_late=True,
    max_retries=10,
    soft_time_limit=300,
    time_limit=330,
)
def fetch_recording_task(self: Task[Any, Any], organization_id: str, recording_id: str) -> str:
    result, attempts = asyncio.run(
        run_fetch_recording(ApiSettings(), organization_id, recording_id)
    )
    if result == "retry":
        raise self.retry(countdown=backoff_s(attempts))
    return result


async def run_purge(settings: ApiSettings, organization_id: str, recording_ids: list[str]) -> int:
    storage = ObjectStorage.from_settings(settings)
    provider = make_provider(settings)
    done = 0
    try:
        async with database(settings) as sm, sm() as s:
            await set_tenant(s, org_id=uuid.UUID(organization_id))
            for rid in recording_ids:  # one by one: what is gone stays noted if the next fails
                done += int(await purge_recording(s, storage, uuid.UUID(rid), provider))
                await s.commit()
                await set_tenant(s, org_id=uuid.UUID(organization_id))
    finally:
        await close_provider(provider)
    return done


@celery_app.task(
    name="telephony.purge_recordings",
    bind=True,
    acks_late=True,
    max_retries=5,
    soft_time_limit=120,
    time_limit=150,
)
def purge_recordings_task(self: Task[Any, Any], organization_id: str, *recording_ids: str) -> int:
    try:
        return asyncio.run(run_purge(ApiSettings(), organization_id, list(recording_ids)))
    except Exception as e:
        raise self.retry(countdown=60) from e


# ---------- reconciliation ----------


async def run_reconcile(settings: ApiSettings) -> dict[str, int]:
    provider = make_provider(settings)
    try:
        async with database(settings) as sm:
            stats = await reconcile_once(sm, settings, provider)
    finally:
        await close_provider(provider)
    return dict(stats.__dict__)


@celery_app.task(name="telephony.reconcile", acks_late=True, soft_time_limit=50, time_limit=58)
def reconcile() -> dict[str, int]:
    result = asyncio.run(run_reconcile(ApiSettings()))
    if any(result.values()):
        log.info("reconcile pass", extra=result)
    return result


# ---------- retention ----------


async def run_retention(settings: ApiSettings, now: datetime | None = None) -> dict[str, int]:
    provider = make_provider(settings)
    storage, at = ObjectStorage.from_settings(settings), now or datetime.now(UTC)
    try:
        async with database(settings) as sm:
            stats = await delete_old(sm, storage, provider, at)
            files = await delete_files(sm, storage, at)
    finally:
        await close_provider(provider)
    return {
        **stats.__dict__,
        "import_files": files.files,
        "import_reports": files.reports,
        "import_files_failed": files.failed,
    }


@celery_app.task(name="telephony.retention", acks_late=True, soft_time_limit=900, time_limit=960)
def retention() -> dict[str, int]:
    result = asyncio.run(run_retention(ApiSettings()))
    if any(result.values()):
        log.info("old recordings and transcripts deleted", extra=result)
    return result


# ---------- repair ----------


async def run_repair(settings: ApiSettings, now: datetime | None = None) -> dict[str, int]:
    at = now or datetime.now(UTC)
    stats = RepairStats()
    errors = 0
    async with database(settings) as sm:
        async with sm() as s:
            orgs = list((await s.execute(select(Organization.id))).scalars())
        for org_id in orgs:
            try:
                async with sm() as s:
                    await set_tenant(s, org_id=org_id)
                    event_ids = await unprocessed_webhooks(s, at)
                    await stale_recordings_and_orphans(s, settings, org_id, at, stats)
                    await stale_imports(s, org_id, at, stats)
                    await s.commit()
                for event_id in event_ids:  # one transaction each, like the normal task
                    async with sm() as s:
                        await set_tenant(s, org_id=org_id)
                        await repair_webhook(s, settings, event_id, stats)
                        await s.commit()
            except Exception:
                errors += 1
                log.exception("repair failed for an organization", extra={"org_id": str(org_id)})
    enqueue(stats.follow)
    return {
        "webhooks": stats.webhooks,
        "recordings": stats.recordings,
        "orphan_calls": stats.orphan_calls,
        "imports": stats.imports,
        "errors": errors,
    }


@celery_app.task(name="telephony.repair", acks_late=True, soft_time_limit=240, time_limit=280)
def repair() -> dict[str, int]:
    result = asyncio.run(run_repair(ApiSettings()))
    if any(result.values()):
        log.warning("repair pass found lost work", extra=result)
    return result
