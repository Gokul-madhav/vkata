"""Beat schedule: the heartbeat (beat -> broker -> worker works end to end), the campaign
dispatcher tick (Phase 4), telephony reconciliation and repair (Phase 5), the call-analysis sweep
(Phase 7), outbound deliveries and the usage rebuild (Phase 9)."""

from __future__ import annotations

from typing import Any


def beat_schedule(  # noqa: PLR0917  (one interval per scheduled task)
    heartbeat_interval_s: float,
    dispatch_interval_s: float = 2.0,
    reconcile_interval_s: float = 60.0,
    analysis_sweep_interval_s: float = 10.0,
    delivery_sweep_interval_s: float = 5.0,
    usage_aggregate_interval_s: float = 600.0,
    repair_interval_s: float = 300.0,
    retention_interval_s: float = 3600.0,
) -> dict[str, dict[str, Any]]:
    return {
        "telephony-repair": {
            "task": "telephony.repair",
            "schedule": repair_interval_s,
            "options": {"expires": repair_interval_s},
        },
        "telephony-retention": {
            "task": "telephony.retention",
            "schedule": retention_interval_s,
            "options": {"expires": retention_interval_s},
        },
        "deliveries-sweep": {
            "task": "deliveries.sweep",
            "schedule": delivery_sweep_interval_s,
            "options": {"expires": delivery_sweep_interval_s},
        },
        "usage-aggregate": {
            "task": "usage.aggregate",
            "schedule": usage_aggregate_interval_s,
            "options": {"expires": usage_aggregate_interval_s},
        },
        "analysis-sweep": {
            "task": "analysis.sweep",
            "schedule": analysis_sweep_interval_s,
            "options": {"expires": analysis_sweep_interval_s},
        },
        "telephony-reconcile": {
            "task": "telephony.reconcile",
            "schedule": reconcile_interval_s,
            "options": {"expires": reconcile_interval_s},
        },
        "campaign-dispatch": {
            "task": "campaigns.dispatch",
            "schedule": dispatch_interval_s,
            # A tick that waited longer than one interval is useless: drop it.
            "options": {"expires": dispatch_interval_s},
        },
        "worker-heartbeat": {
            "task": "worker.ping",
            "schedule": heartbeat_interval_s,
            "kwargs": {"source": "beat"},
            "options": {"expires": heartbeat_interval_s},
        },
    }
