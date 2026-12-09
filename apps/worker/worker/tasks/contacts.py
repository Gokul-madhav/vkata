"""contacts.import_file: import one confirmed contact file.

The work is api code (`app.modules.contacts.imports.run_import`); this module gives it an event
loop, a database connection as `app_user` (RLS applies, the org context comes from the task
arguments) and the storage client.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from app.common.storage import ObjectStorage
from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.session import create_engine, create_sessionmaker
from app.modules.contacts.imports import run_import
from worker.celery_app import celery_app

log = logging.getLogger(__name__)


async def run(settings: ApiSettings, organization_id: str, import_id: str) -> str:
    engine = create_engine(settings, pooled=False)
    try:
        return await run_import(
            create_sessionmaker(engine),
            ObjectStorage.from_settings(settings),
            settings,
            organization_id=uuid.UUID(organization_id),
            import_id=uuid.UUID(import_id),
        )
    finally:
        await engine.dispose()


@celery_app.task(
    name="contacts.import_file",
    acks_late=True,  # redelivered if the worker dies; existing numbers are matched, not duplicated
    soft_time_limit=1200,
    time_limit=1260,
)
def import_file(organization_id: str, import_id: str) -> str:
    status = asyncio.run(run(ApiSettings(), organization_id, import_id))
    log.info("contact import done", extra={"import_id": import_id, "status": status})
    return status
