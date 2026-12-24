"""Uploaded contact files don't stay: they hold names and numbers of people.

- The file goes when its import ends (completed or failed); one never confirmed after 24 hours.
- The report of problem rows can be downloaded for 24 hours, then it goes.
- When a person is erased, files and reports from before that with their number go at once.

`delete_files` does all of it. It runs every hour for everybody (worker task telephony.retention)
and right after an erasure for that business. Safe to repeat: what fails is tried next time.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.common.storage import ObjectStorage, StorageError
from app.database.tenant import set_tenant
from app.modules.contacts.imports import ImportError_, read_table
from app.modules.contacts.models import ContactImport, Suppression
from app.modules.organizations.models import Organization

log = logging.getLogger(__name__)
CLEAN_FILES = "contacts.clean_files"
KEEP = timedelta(hours=24)
GIVE_UP = timedelta(hours=48)  # an import that never ends, after all repairs
BATCH = 200  # files per business and pass
ANY_ROWS = 10_000_000  # the row limit was checked at upload
NOT_FINISHED = "Not finished within 24 hours, so the file was deleted. Upload it again."
ERASED = "A person in this file asked for their data to be deleted. Upload a file without them."


@dataclass
class FileStats:
    files: int = 0
    reports: int = 0
    failed: int = 0


async def drop_file(storage: ObjectStorage, imp: ContactImport, now: datetime) -> None:
    await asyncio.to_thread(storage.delete, imp.s3_key)
    imp.file_deleted_at = now


async def drop_report(storage: ObjectStorage, imp: ContactImport) -> None:
    if imp.error_report_s3_key:
        await asyncio.to_thread(storage.delete, imp.error_report_s3_key)
        imp.error_report_s3_key = None


def has_number(data: bytes, file_format: str, phones: Iterable[str]) -> bool:
    """Is one of these numbers (+91…) anywhere in the file, however it is written?"""
    wanted = [p[-10:] for p in phones]
    try:
        _, rows = read_table(data, file_format, ANY_ROWS)
    except ImportError_:
        return True  # can't look inside: rather delete it
    for cells in rows:
        digits = "|".join(re.sub(r"\D", "", c) for c in cells)
        if any(w in digits for w in wanted):
            return True
    return False


async def _names_erased(
    storage: ObjectStorage, key: str, file_format: str, since: datetime, erased: dict[str, datetime]
) -> bool:
    phones = [p for p, at in erased.items() if at > since]
    if not phones:
        return False
    try:
        data = await asyncio.to_thread(storage.get_bytes, key)
    except StorageError:
        return True  # already gone, or unreadable
    return await asyncio.to_thread(has_number, data, file_format, phones)


async def _one(
    s: AsyncSession,
    storage: ObjectStorage,
    import_id: uuid.UUID,
    erased: dict[str, datetime],
    now: datetime,
) -> tuple[int, int]:
    imp = await s.get(ContactImport, import_id, with_for_update=True)
    if imp is None:
        return 0, 0
    files = reports = 0
    if imp.file_deleted_at is None:
        old = {"uploaded": KEEP, "importing": GIVE_UP}.get(imp.status)
        ended = old is None or imp.created_at < now - old
        theirs = not ended and await _names_erased(
            storage, imp.s3_key, imp.file_format, imp.created_at, erased
        )
        if ended or theirs:
            await drop_file(storage, imp, now)
            files = 1
            # A running import has read its file already and skips erased people by itself.
            if old is not None and not (theirs and imp.status == "importing"):
                imp.status, imp.error = "failed", ERASED if theirs else NOT_FINISHED
                imp.completed_at = now
    if imp.error_report_s3_key:
        made = imp.completed_at or imp.created_at
        if made < now - KEEP or await _names_erased(
            storage, imp.error_report_s3_key, "csv", made, erased
        ):
            await drop_report(storage, imp)
            reports = 1
    return files, reports


async def delete_files(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    now: datetime,
    organization_id: uuid.UUID | None = None,
) -> FileStats:
    stats = FileStats()
    async with sessionmaker() as s:
        orgs = (
            [organization_id] if organization_id else list(await s.scalars(select(Organization.id)))
        )
    for org_id in orgs:
        async with sessionmaker() as s:
            await set_tenant(s, org_id=org_id)
            held = or_(
                ContactImport.file_deleted_at.is_(None),
                ContactImport.error_report_s3_key.is_not(None),
            )
            ids = list(
                await s.scalars(
                    select(ContactImport.id)
                    .where(and_(ContactImport.organization_id == org_id, held))
                    .order_by(ContactImport.created_at)
                    .limit(BATCH)
                )
            )
            if not ids:
                continue
            erased = {
                phone: at
                for phone, at in await s.execute(
                    select(Suppression.phone_e164, Suppression.erased_at).where(
                        Suppression.organization_id == org_id,
                        Suppression.erased_at > now - GIVE_UP - KEEP,
                    )
                )
                if at is not None
            }
        for import_id in ids:
            try:
                async with sessionmaker() as s:
                    await set_tenant(s, org_id=org_id)
                    files, reports = await _one(s, storage, import_id, erased, now)
                    await s.commit()
                stats.files += files
                stats.reports += reports
            except Exception:
                stats.failed += 1
                log.exception("import file not deleted", extra={"import_id": str(import_id)})
    return stats
