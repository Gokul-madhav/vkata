"""The call filters shared by the call history and the analytics API (Phase 8).

Dates filter on `calls.queued_at` (when the call was created). Outcome, intent and sentiment
are the *displayed* analysis values (a human correction wins over the AI value).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import Query
from sqlalchemy import ColumnElement, Select, and_, exists
from sqlalchemy.orm import aliased

from app.modules.agents.models import AgentVersion
from app.modules.analysis.models import CallAnalysis
from app.modules.calls.models import Call


@dataclass(frozen=True)
class CallFilters:
    date_from: date | None = None
    date_to: date | None = None  # inclusive
    campaign_id: uuid.UUID | None = None
    agent_id: uuid.UUID | None = None
    status: str | None = None
    outcome: str | None = None
    intent: str | None = None
    sentiment: str | None = None
    direction: str | None = None  # inbound | outbound
    tz: str = "Asia/Kolkata"

    def bounds(self) -> tuple[datetime | None, datetime | None]:
        zone = ZoneInfo(self.tz)
        start = datetime.combine(self.date_from, time.min, zone) if self.date_from else None
        end = (
            datetime.combine(self.date_to + timedelta(days=1), time.min, zone)
            if self.date_to
            else None
        )
        return start, end

    def conditions(self, org_id: uuid.UUID) -> list[ColumnElement[bool]]:
        cond: list[ColumnElement[bool]] = [Call.organization_id == org_id]
        start, end = self.bounds()
        if start is not None:
            cond.append(Call.queued_at >= start)
        if end is not None:
            cond.append(Call.queued_at < end)
        if self.campaign_id is not None:
            cond.append(Call.campaign_id == self.campaign_id)
        if self.status:
            cond.append(Call.status == self.status)
        if self.direction:
            cond.append(Call.direction == self.direction)
        if self.agent_id is not None:
            # Aliased: the analytics queries join these tables themselves.
            av = aliased(AgentVersion)
            cond.append(
                exists().where(av.id == Call.agent_version_id, av.agent_id == self.agent_id)
            )
        ca = aliased(CallAnalysis)
        analysed: list[ColumnElement[bool]] = []
        if self.outcome:
            analysed.append(ca.outcome == self.outcome)
        if self.intent:
            analysed.append(ca.buying_intent == self.intent)
        if self.sentiment:
            analysed.append(ca.sentiment == self.sentiment)
        if analysed:
            cond.append(exists().where(ca.call_id == Call.id, and_(*analysed)))
        return cond

    def apply(self, stmt: Select[Any], org_id: uuid.UUID) -> Select[Any]:
        return stmt.where(*self.conditions(org_id))


def call_filters(  # noqa: PLR0917  (one query parameter each)
    date_from: date | None = None,
    date_to: date | None = None,
    campaign_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
    status: Annotated[str | None, Query(max_length=30)] = None,
    outcome: Annotated[str | None, Query(max_length=30)] = None,
    intent: Annotated[str | None, Query(max_length=10)] = None,
    sentiment: Annotated[str | None, Query(max_length=10)] = None,
    direction: Annotated[str | None, Query(pattern=r"^(inbound|outbound)$")] = None,
) -> CallFilters:
    """FastAPI dependency: the filters from the query string."""
    return CallFilters(
        date_from=date_from,
        date_to=date_to,
        campaign_id=campaign_id,
        agent_id=agent_id,
        status=status or None,
        outcome=outcome or None,
        intent=intent or None,
        sentiment=sentiment or None,
        direction=direction or None,
    )
