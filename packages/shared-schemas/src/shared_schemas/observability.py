"""Sentry setup shared by every service. Off unless SENTRY_DSN is set.

Data collection is restricted explicitly: no user info, request bodies, SQL parameters,
queue payloads or stack-frame variables, because any of those can carry phone
numbers, names or transcripts (master prompt section 11: PII-redacted logs).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

import sentry_sdk

from shared_schemas.settings import BaseServiceSettings

if TYPE_CHECKING:
    from sentry_sdk._types import DataCollectionUserOptions

PRIVATE_DATA_COLLECTION: DataCollectionUserOptions = {
    "user_info": False,
    "http_bodies": [],
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def init_sentry(
    settings: BaseServiceSettings,
    *,
    release: str,
    integrations: Sequence[Any] = (),
) -> bool:
    """Initialise Sentry if configured. Returns whether it was enabled."""
    if not settings.sentry_enabled:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        release=release,
        integrations=list(integrations),
        traces_sample_rate=settings.sentry_traces_sample_rate,
        data_collection=PRIVATE_DATA_COLLECTION,
    )
    return True
