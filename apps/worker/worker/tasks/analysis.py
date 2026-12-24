"""Call analysis tasks (Phase 7). The logic is api code (app/modules/analysis/service.py).

- analysis.sweep: beat, every few seconds: claim due calls from analysis_queue, enqueue one
  analysis.analyse_call per call.
- analysis.analyse_call: analyse one call in its tenant. A retryable model error (rate limit,
  outage) puts the call back in the queue with a backoff; anything else, or the last attempt,
  marks the analysis failed (a manager can re-run it from the call page).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import update

from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.tenant import set_tenant
from app.modules.analysis.analyzer import AnalysisError, Analyzer, create_analyzer
from app.modules.analysis.models import AnalysisQueue
from app.modules.analysis.service import analyse_call, claim, dequeue, failed
from app.modules.platform_admin.alarms import note_problem, problem_in
from worker.celery_app import celery_app
from worker.tasks.telephony import database

log = logging.getLogger(__name__)


def backoff_s(attempt: int) -> int:
    return int(min(60 * 2 ** max(0, attempt - 1), 1800))


async def run_sweep(settings: ApiSettings) -> int:
    async with database(settings) as sm:
        claimed = await claim(sm, settings)
    for org_id, call_id, attempt in claimed:
        celery_app.send_task("analysis.analyse_call", args=[str(org_id), str(call_id), attempt])
    return len(claimed)


@celery_app.task(name="analysis.sweep", acks_late=True, soft_time_limit=20, time_limit=30)
def sweep_task() -> int:
    return asyncio.run(run_sweep(ApiSettings()))


async def run_analyse(
    settings: ApiSettings,
    organization_id: str,
    call_id: str,
    attempt: int,
    analyzer: Analyzer | None = None,
) -> str:
    model = analyzer or create_analyzer(settings)
    try:
        return await _analyse(settings, organization_id, call_id, attempt, model)
    finally:
        if analyzer is None:
            await model.aclose()  # inside this event loop, before asyncio.run closes it


async def _analyse(
    settings: ApiSettings, organization_id: str, call_id: str, attempt: int, model: Analyzer
) -> str:
    org, cid = uuid.UUID(organization_id), uuid.UUID(call_id)
    async with database(settings) as sm, sm() as s:
        await set_tenant(s, org_id=org)
        try:
            what = await analyse_call(s, settings, model, cid)
        except AnalysisError as e:
            await s.rollback()
            if problem := problem_in(str(e)):
                async with Redis.from_url(settings.redis_url) as redis:
                    await note_problem(redis, "claude", problem)
            last = attempt >= settings.analysis_max_attempts
            if e.retryable and not last:
                async with sm() as q:
                    await q.execute(
                        update(AnalysisQueue)
                        .where(AnalysisQueue.call_id == cid)
                        .values(due_at=datetime.now(UTC) + timedelta(seconds=backoff_s(attempt)))
                    )
                    await q.commit()
                log.warning("analysis: will retry", extra={"call_id": call_id, "error": str(e)})
                return "retry"
            await set_tenant(s, org_id=org)
            await failed(s, cid, str(e))
            await dequeue(s, cid)
            await s.commit()
            log.warning("analysis failed", extra={"call_id": call_id, "error": str(e)})
            return "failed"
        except Exception:
            # A fault of our own: the lease brings the call back, but not for ever (each try
            # may cost a model request).
            if attempt < settings.analysis_max_attempts:
                raise
            log.exception("analysis crashed on the last try", extra={"call_id": call_id})
            await s.rollback()
            await set_tenant(s, org_id=org)
            await failed(s, cid, "Something went wrong while analysing this call.")
            await dequeue(s, cid)
            await s.commit()
            return "failed"
        if what == "not_ended":
            return what  # stays queued; claimed again after the lease
        await dequeue(s, cid)
        await s.commit()
    log.info("call analysed", extra={"call_id": call_id, "source": what})
    return what


@celery_app.task(name="analysis.analyse_call", acks_late=True, soft_time_limit=240, time_limit=300)
def analyse_call_task(organization_id: str, call_id: str, attempt: int = 1) -> str:
    return asyncio.run(run_analyse(ApiSettings(), organization_id, call_id, attempt))
