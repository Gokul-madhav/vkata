"""knowledge.process_document: extract, chunk and embed one knowledge document.

The work itself is api service code (`app.modules.knowledge.service.process_document`); this
module only gives it an event loop, a database connection as `app_user` (RLS applies, the org
context comes from the task arguments) and the storage/embedding clients.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from app.common.embeddings import create_embedder
from app.common.storage import ObjectStorage
from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.session import create_engine, create_sessionmaker
from app.modules.knowledge.models import EMBEDDING_DIM
from app.modules.knowledge.service import process_document as process
from worker.celery_app import celery_app

log = logging.getLogger(__name__)


async def run(settings: ApiSettings, organization_id: str, document_id: str) -> str:
    engine = create_engine(settings, pooled=False)
    try:
        return await process(
            create_sessionmaker(engine),
            ObjectStorage.from_settings(settings),
            create_embedder(settings, EMBEDDING_DIM),
            settings,
            organization_id=uuid.UUID(organization_id),
            document_id=uuid.UUID(document_id),
        )
    finally:
        await engine.dispose()


@celery_app.task(
    name="knowledge.process_document",
    acks_late=True,  # redelivered if the worker dies mid-task; processing is idempotent
    soft_time_limit=600,
    time_limit=660,
)
def process_document(organization_id: str, document_id: str) -> str:
    status = asyncio.run(run(ApiSettings(), organization_id, document_id))
    log.info("knowledge task done", extra={"document_id": document_id, "status": status})
    return status
