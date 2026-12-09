"""Worker settings (environment variables, see .env.example)."""

from __future__ import annotations

from functools import lru_cache

from shared_schemas.settings import BaseServiceSettings


class WorkerSettings(BaseServiceSettings):
    service_name: str = "worker"
    redis_url: str = "redis://localhost:6379/0"
    # Separate DB index for results so broker keys and results don't mix.
    celery_result_backend: str = "redis://localhost:6379/1"
    # Must exceed the longest task; unacked tasks are redelivered after this (crash recovery).
    celery_visibility_timeout_s: int = 3600
    heartbeat_interval_s: float = 300.0
    # Campaign dispatcher tick (call-lifecycle.md section 4).
    dispatch_interval_s: float = 2.0
    # Telephony reconciliation tick (docs/telephony.md section 5).
    reconcile_interval_s: float = 60.0
    analysis_sweep_interval_s: float = 10.0
    # Phase 9: outbound webhooks/integrations, and the daily usage rebuild.
    delivery_sweep_interval_s: float = 5.0
    usage_aggregate_interval_s: float = 600.0


@lru_cache
def get_settings() -> WorkerSettings:
    return WorkerSettings()
