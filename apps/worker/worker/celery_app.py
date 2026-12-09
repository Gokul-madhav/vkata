"""Celery application. Run:
celery -A worker.celery_app:celery_app worker -l INFO
celery -A worker.celery_app:celery_app beat -l INFO
"""

from __future__ import annotations

from importlib.metadata import version

from celery import Celery
from celery.signals import setup_logging
from sentry_sdk.integrations.celery import CeleryIntegration

from shared_schemas.logging import configure_logging
from shared_schemas.observability import init_sentry
from worker import request_ids  # noqa: F401  (connects the request-ID signals)
from worker.schedulers.beat import beat_schedule
from worker.settings import WorkerSettings, get_settings

WORKER_VERSION = version("vkata-worker")


def create_celery(settings: WorkerSettings) -> Celery:
    app = Celery("vkata", broker=settings.redis_url, backend=settings.celery_result_backend)
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        # Durable delivery: ack after the task finishes, redeliver if the worker dies mid-task.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_transport_options={"visibility_timeout": settings.celery_visibility_timeout_s},
        broker_connection_retry_on_startup=True,
        result_expires=3600,
        task_default_queue="default",
        worker_hijack_root_logger=False,
        beat_schedule=beat_schedule(
            settings.heartbeat_interval_s,
            settings.dispatch_interval_s,
            settings.reconcile_interval_s,
            settings.analysis_sweep_interval_s,
            settings.delivery_sweep_interval_s,
            settings.usage_aggregate_interval_s,
        ),
        include=[
            "worker.tasks.ping",
            "worker.tasks.knowledge",
            "worker.tasks.contacts",
            "worker.tasks.campaigns",
            "worker.tasks.telephony",
            "worker.tasks.analysis",
            "worker.tasks.deliveries",
            "worker.tasks.usage",
        ],
    )
    return app


settings = get_settings()


@setup_logging.connect
def _logging(**_: object) -> None:
    configure_logging(settings.service_name, settings.log_level, json_output=settings.log_json)


init_sentry(settings, release=WORKER_VERSION, integrations=[CeleryIntegration()])

celery_app = create_celery(settings)
