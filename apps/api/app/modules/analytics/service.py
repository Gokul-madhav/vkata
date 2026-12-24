"""Analytics (Phase 8, master prompt section 5I). Plain aggregate SQL over persisted records
(calls, call_analytics, call_turn_metrics, followup_tasks); no materialised views yet.

Definitions (also shown on the Analytics page):
- total: calls created in the range (queued_at), any status.
- dialled: handed to the phone provider (dispatched_at set).
- answered: the person picked up (answered_at set).
- answer_rate: of the calls we dialled, how many were picked up (`answer_counts`). The one
  definition, also on the calls page; calls that people make to the business don't count here.
- successful: a conversation: answered, ended normally (status completed) and the person spoke.
- failed: status failed or blocked_compliance.
- avg_duration_s: mean talk time of answered calls. total_minutes: billed seconds (talk
  seconds when the provider sent no billing) / 60.
- outcome / intent / sentiment / satisfaction: the displayed analysis values (corrections win).
- positive outcome: interested, callback_requested or meeting_scheduled.
- latency: per-turn response time (end of caller speech -> first agent audio), the opening
  turn excluded.
- cost_per_call: provider cost / calls that have a cost.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agents.models import Agent, AgentVersion
from app.modules.analysis.models import CallAnalysis
from app.modules.analysis.schema import NO_SPEECH
from app.modules.analytics.filters import CallFilters
from app.modules.billing.service import billed_seconds
from app.modules.calls.models import Call
from app.modules.campaigns.models import Campaign
from app.modules.conversations.models import FollowUpTask, TurnMetric

Bucket = Literal["day", "week", "month"]
POSITIVE = ("interested", "callback_requested", "meeting_scheduled")
SATISFACTION_BUCKETS = ((0, 20), (20, 40), (40, 60), (60, 80), (80, 101))


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def answer_counts() -> tuple[Any, Any]:
    """(picked up, dialled): the two sides of the answer rate."""
    dialled = Call.dispatched_at.is_not(None) & (Call.direction == "outbound")
    return (
        func.count(Call.id).filter(dialled, Call.answered_at.is_not(None)),
        func.count(Call.id).filter(dialled),
    )


def _conversation() -> Any:
    """Needs CallAnalysis outer-joined."""
    return and_(
        Call.answered_at.is_not(None),
        Call.status == "completed",
        func.coalesce(CallAnalysis.outcome, "") != NO_SPEECH,
    )


@dataclass
class Group:
    id: uuid.UUID | None
    name: str
    calls: int
    dialled: int
    answered: int
    picked_up: int
    successful: int
    positive: int
    avg_duration_s: float | None

    @property
    def answer_rate(self) -> float | None:
        return _ratio(self.picked_up, self.dialled)


def _counts() -> list[Any]:
    answered = Call.answered_at.is_not(None)
    picked_up, dialled = answer_counts()
    return [
        func.count(Call.id).label("calls"),
        dialled.label("dialled"),
        func.count(Call.id).filter(answered).label("answered"),
        picked_up.label("picked_up"),
        func.count(Call.id).filter(_conversation()).label("ok"),
        func.count(Call.id).filter(CallAnalysis.outcome.in_(POSITIVE)).label("positive"),
        func.avg(Call.duration_s).filter(answered).label("avg_d"),
    ]


async def summary(
    session: AsyncSession,
    org_id: uuid.UUID,
    f: CallFilters,
    *,
    bucket: Bucket = "day",
    now: datetime | None = None,
) -> dict[str, Any]:
    at = now or datetime.now(UTC)
    cond = f.conditions(org_id)
    answered = Call.answered_at.is_not(None)
    picked_up, dialled_calls = answer_counts()

    row = (
        await session.execute(
            select(
                func.count(Call.id),
                dialled_calls,
                func.count(Call.id).filter(answered),
                func.count(Call.id).filter(_conversation()),
                func.count(Call.id).filter(Call.status.in_(("failed", "blocked_compliance"))),
                func.count(Call.id).filter(Call.status == "no_answer"),
                func.count(Call.id).filter(Call.status == "busy"),
                func.avg(Call.duration_s).filter(answered),
                func.coalesce(func.sum(billed_seconds()), 0),
                func.coalesce(func.sum(Call.cost_amount), 0),
                func.count(Call.id).filter(Call.cost_amount.is_not(None)),
                picked_up,
            )
            .select_from(Call)
            .outerjoin(CallAnalysis, CallAnalysis.call_id == Call.id)
            .where(*cond)
        )
    ).one()
    total, dialled, n_answered, ok, failed, no_answer, busy = (int(x) for x in row[:7])
    avg_d, billed_s, cost, with_cost = row[7], int(row[8]), row[9], int(row[10])
    currencies = sorted(
        c
        for c in (
            await session.scalars(
                select(Call.cost_currency).where(*cond, Call.cost_currency.is_not(None)).distinct()
            )
        )
        if c
    )

    async def dist(column: Any) -> dict[str, int]:
        rows = await session.execute(
            select(column, func.count())
            .select_from(Call)
            .join(CallAnalysis, CallAnalysis.call_id == Call.id)
            .where(*cond, CallAnalysis.status == "done", column.is_not(None))
            .group_by(column)
        )
        return {str(k): int(v) for k, v in rows.all()}

    sat_rows = (
        await session.execute(
            select(CallAnalysis.satisfaction_score)
            .select_from(Call)
            .join(CallAnalysis, CallAnalysis.call_id == Call.id)
            .where(*cond, CallAnalysis.satisfaction_score.is_not(None))
        )
    ).scalars()
    scores = [int(s) for s in sat_rows if s is not None]
    satisfaction = {
        "buckets": [
            {"from": lo, "to": min(hi, 100), "calls": sum(1 for s in scores if lo <= s < hi)}
            for lo, hi in SATISFACTION_BUCKETS
        ],
        "average": round(sum(scores) / len(scores), 1) if scores else None,
        "calls": len(scores),
    }

    # Latency over the calls in scope (opening turn excluded).
    lat = (
        await session.execute(
            select(
                func.percentile_cont(0.5).within_group(TurnMetric.total_ms),
                func.percentile_cont(0.95).within_group(TurnMetric.total_ms),
                func.count(TurnMetric.id),
            )
            .select_from(TurnMetric)
            .join(Call, Call.id == TurnMetric.call_id)
            .where(*cond, TurnMetric.turn_no > 0)
        )
    ).one()

    async def groups(key: Any, name: Any, joins: list[tuple[Any, Any]]) -> list[Group]:
        stmt = select(key, name, *_counts()).select_from(Call)
        for target, on in joins:
            stmt = stmt.outerjoin(target, on)
        stmt = (
            stmt.outerjoin(CallAnalysis, CallAnalysis.call_id == Call.id)
            .where(*cond)
            .group_by(key, name)
            .order_by(func.count(Call.id).desc())
        )
        return [
            Group(
                id=k,
                name=str(n) if n is not None else "No campaign (test calls)",
                calls=int(c),
                dialled=int(dl),
                answered=int(a),
                picked_up=int(up),
                successful=int(s),
                positive=int(p),
                avg_duration_s=round(float(d), 1) if d is not None else None,
            )
            for k, n, c, dl, a, up, s, p, d in (await session.execute(stmt)).all()
        ]

    by_campaign = await groups(
        Call.campaign_id, Campaign.name, [(Campaign, Campaign.id == Call.campaign_id)]
    )
    by_agent = await groups(
        AgentVersion.agent_id,
        Agent.name,  # today's name: a renamed agent stays one line
        [
            (AgentVersion, AgentVersion.id == Call.agent_version_id),
            (Agent, Agent.id == AgentVersion.agent_id),
        ],
    )

    local = func.timezone(f.tz, Call.queued_at)
    period = func.date_trunc(literal(bucket), local)
    trend_rows = (
        await session.execute(
            select(
                period.label("p"),
                func.count(Call.id),
                func.count(Call.id).filter(answered),
                func.count(Call.id).filter(_conversation()),
            )
            .select_from(Call)
            .outerjoin(CallAnalysis, CallAnalysis.call_id == Call.id)
            .where(*cond)
            .group_by("p")
            .order_by("p")
        )
    ).all()

    zone = ZoneInfo(f.tz)
    today = datetime.combine(at.astimezone(zone).date(), time.min, zone)
    open_tasks = and_(
        FollowUpTask.organization_id == org_id,
        FollowUpTask.status == "open",
    )
    fu = (
        await session.execute(
            select(
                func.count(FollowUpTask.id),
                func.count(FollowUpTask.id).filter(FollowUpTask.due_at < at),
                func.count(FollowUpTask.id).filter(
                    FollowUpTask.due_at >= today, FollowUpTask.due_at < today + timedelta(days=1)
                ),
                func.count(FollowUpTask.id).filter(FollowUpTask.assigned_to.is_(None)),
            ).where(open_tasks)
        )
    ).one()

    return {
        "totals": {
            "calls": total,
            "dialled": dialled,
            "answered": n_answered,
            "successful": ok,
            "failed": failed,
            "no_answer": no_answer,
            "busy": busy,
            "answer_rate": _ratio(int(row[11]), dialled),
            "success_rate": _ratio(ok, dialled),
            "avg_duration_s": round(float(avg_d), 1) if avg_d is not None else None,
            "total_minutes": round(billed_s / 60, 1),
        },
        "outcomes": await dist(CallAnalysis.outcome),
        "intent": await dist(CallAnalysis.buying_intent),
        "sentiment": await dist(CallAnalysis.sentiment),
        "satisfaction": satisfaction,
        "latency": {
            "p50_ms": round(float(lat[0])) if lat[0] is not None else None,
            "p95_ms": round(float(lat[1])) if lat[1] is not None else None,
            "turns": int(lat[2]),
        },
        "cost": {
            "total": str(cost),
            "per_call": str(round(cost / with_cost, 5)) if with_cost else None,
            "calls_with_cost": with_cost,
            "currencies": currencies,
        },
        "by_campaign": [_group(g) for g in by_campaign],
        "by_agent": [_group(g) for g in by_agent],
        "trend": {
            "bucket": bucket,
            "points": [
                {
                    "period": p.date().isoformat(),
                    "calls": int(c),
                    "answered": int(a),
                    "successful": int(s),
                }
                for p, c, a, s in trend_rows
            ],
        },
        "followups": {
            "open": int(fu[0]),
            "overdue": int(fu[1]),
            "due_today": int(fu[2]),
            "unassigned": int(fu[3]),
        },
        "filters": {"timezone": f.tz},
    }


def _group(g: Group) -> dict[str, Any]:
    return {
        "id": str(g.id) if g.id else None,
        "name": g.name,
        "calls": g.calls,
        "dialled": g.dialled,
        "answered": g.answered,
        "successful": g.successful,
        "positive": g.positive,
        "answer_rate": g.answer_rate,
        "avg_duration_s": g.avg_duration_s,
    }
