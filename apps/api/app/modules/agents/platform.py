"""Which speech-to-text, AI and voice models run the calls: one choice for every business, made by
the Vakta operator (Vakta admin → Providers). Businesses neither see nor change it.

It is read when a call (or a test) starts and replaces whatever the agent's saved config says, so
a change reaches every agent at once, already published ones included.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agents.config import Providers
from app.modules.platform_admin.models import PlatformSetting

log = logging.getLogger(__name__)
KEY = "providers"


async def platform_providers(session: AsyncSession) -> Providers:
    row = await session.get(PlatformSetting, KEY)
    if row is None:
        return Providers()
    try:
        return Providers.model_validate(row.value)
    except ValidationError:  # a model that has left the catalog must not stop calls
        log.error("saved platform providers are no longer offered; using the defaults")
        return Providers()


async def save_platform_providers(session: AsyncSession, providers: Providers) -> None:
    value = providers.model_dump(mode="json")
    row = await session.get(PlatformSetting, KEY, with_for_update=True)
    if row is None:
        session.add(PlatformSetting(key=KEY, value=value))
    else:
        row.value = value


async def with_platform_providers(session: AsyncSession, config: dict[str, Any]) -> dict[str, Any]:
    """The config a call runs with."""
    return {**config, "providers": (await platform_providers(session)).model_dump(mode="json")}
