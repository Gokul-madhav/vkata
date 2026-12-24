"""Delete what is older than a business keeps it (worker task telephony.retention, every hour).

- Recordings: `organizations.recording_retention_days` (15) after the call was recorded: our file
  and the phone company's copy. The row stays, marked `deleted`, so the call still shows it had one.
- Erased people: recordings marked `deleted` whose file or phone-company copy is still there
  (the queue, S3 or the phone company was down).
- Transcripts: `organizations.transcript_retention_days` (180) after the call ended: the words are
  replaced, as when a contact is erased. The short summary stays.

Each recording is its own transaction: a failure leaves that one for the next hour.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.common.storage import ObjectStorage
from app.database.tenant import set_tenant
from app.modules.analysis.service import TOO_OLD
from app.modules.calls.models import Call, Recording
from app.modules.conversations.models import TranscriptSegment
from app.modules.organizations.models import Organization
from app.modules.telephony.base import TelephonyProvider

log = logging.getLogger(__name__)
REMOVED = TOO_OLD
BATCH = 200  # recordings per business and pass


@dataclass
class RetentionStats:
    recordings: int = 0
    transcript_lines: int = 0
    failed: int = 0


async def _recording(
    s: AsyncSession, storage: ObjectStorage, provider: TelephonyProvider, rec_id: uuid.UUID
) -> None:
    rec = await s.get(Recording, rec_id, with_for_update=True)
    if rec is None or rec.files_deleted_at is not None:
        return
    if rec.provider == provider.name and rec.provider_recording_id:
        await provider.delete_recording(rec.provider_recording_id)
    if rec.s3_key:
        await asyncio.to_thread(storage.delete, rec.s3_key)
    rec.status, rec.s3_key, rec.size_bytes, rec.source_url = "deleted", None, None, None
    if rec.provider == provider.name:
        rec.files_deleted_at = datetime.now(UTC)


async def delete_old(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    provider: TelephonyProvider,
    now: datetime,
) -> RetentionStats:
    stats = RetentionStats()
    async with sessionmaker() as s:
        orgs = (
            await s.execute(
                select(
                    Organization.id,
                    Organization.recording_retention_days,
                    Organization.transcript_retention_days,
                )
            )
        ).all()
    for org_id, recording_days, transcript_days in orgs:
        async with sessionmaker() as s:
            await set_tenant(s, org_id=org_id)
            ids = list(
                (
                    await s.execute(
                        select(Recording.id)
                        .where(
                            Recording.organization_id == org_id,
                            or_(
                                and_(
                                    Recording.status != "deleted",
                                    Recording.created_at < now - timedelta(days=recording_days),
                                ),
                                # Erased, but a copy could not be deleted at that moment.
                                and_(
                                    Recording.status == "deleted",
                                    Recording.files_deleted_at.is_(None),
                                    or_(
                                        Recording.provider == provider.name,
                                        Recording.s3_key.is_not(None),
                                    ),
                                ),
                            ),
                        )
                        .order_by(Recording.created_at)
                        .limit(BATCH)
                    )
                ).scalars()
            )
            lines = await s.execute(
                update(TranscriptSegment)
                .where(
                    TranscriptSegment.organization_id == org_id,
                    TranscriptSegment.text.not_in((REMOVED, "[erased]")),
                    TranscriptSegment.call_id.in_(
                        select(Call.id).where(
                            Call.organization_id == org_id,
                            Call.ended_at < now - timedelta(days=transcript_days),
                        )
                    ),
                )
                .values(text=REMOVED)
                .returning(TranscriptSegment.id)
            )
            stats.transcript_lines += len(lines.all())
            await s.commit()
        for rec_id in ids:
            try:
                async with sessionmaker() as s:
                    await set_tenant(s, org_id=org_id)
                    await _recording(s, storage, provider, rec_id)
                    await s.commit()
                stats.recordings += 1
            except Exception:
                stats.failed += 1
                log.exception("old recording not deleted", extra={"recording_id": str(rec_id)})
    return stats
