"""Emails to the platform admins when calls start failing (runbook: provider-outage.md).

Two kinds of trouble:
- A vendor refuses our account (wrong key, no credits). Whoever meets the refusal notes it here
  (`note_problem`): the dispatcher for Plivo, the voice engine for Sarvam and Claude, the call
  analysis for Claude. No vendor is ever called just to check.
- Many calls failed: at least MIN_CALLS ended in the last 30 minutes and FAILED_SHARE of them
  for a technical reason (nobody picking up is not one).

At most one email per kind in 6 hours, and one more when it works again. "Works again" is only
said after a real call (or analysis) that went well. No customer data in these emails.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.common.email import EmailMessage, EmailSender
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.analysis.models import CallAnalysis
from app.modules.calls.models import Call
from app.modules.organizations.models import Organization

log = logging.getLogger(__name__)

SEEN, OPEN, MAILED = "alarm:seen", "alarm:open", "alarm:mailed:"
QUIET_S = 6 * 3600
FRESH_S = 15 * 60  # an older refusal is no news
WINDOW = timedelta(minutes=30)
MIN_CALLS, FAILED_SHARE = 5, 0.6
CALLS = "calls"
VENDORS = {"plivo": "Plivo (phone calls)", "sarvam": "Sarvam (the voice)", "claude": "Claude (AI)"}
WHAT = {
    "signin": "does not accept our key any more",
    "credits": "says that our account has no credits left",
}
_CREDITS = re.compile(
    r"credit balance|insufficient (?:credits?|balance|funds)|payment required|\b402\b"
    r"|(?:out of|no) credits?|credits? (?:are |have been )?exhausted|low balance"
)
_SIGNIN = re.compile(r"\b401\b|unauthori[sz]ed|authentication|api key was rejected|invalid api key")
# The person's own phone or number: calling worked, so it says nothing about us.
_THEIR_SIDE = (
    "%invalid%dest%", "%unalloc%", "%invalid%number%", "%number%changed%", "%out%of%service%",
    "%not%registered%", "%absent%", "%unreachable%", "%barred%", "%spam%", "%dnd%", "%reject%",
    "%declin%", "%busy%", "%no%answer%", "%cancel%",
)  # fmt: skip


def problem_in(message: str) -> str | None:
    """Is this error text about our account? "credits", "signin" or None."""
    text = message.lower()
    if _CREDITS.search(text):
        return "credits"
    return "signin" if _SIGNIN.search(text) else None


async def note_problem(redis: Redis, vendor: str, problem: str | None) -> None:
    if problem not in WHAT or vendor not in VENDORS:
        return
    log.error("a vendor refuses our account", extra={"vendor": vendor, "problem": problem})
    try:
        await redis.hset(SEEN, f"{vendor}:{problem}", int(time.time()))
    except RedisError:
        log.warning("could not store the vendor problem")


@dataclass
class Facts:
    """Over all businesses. Only counts and times leave their tenant context."""

    ended: int = 0
    failed: int = 0
    talked_at: datetime | None = None  # the last call that went well
    analysed_at: datetime | None = None

    @property
    def failing(self) -> bool:
        return self.ended >= MIN_CALLS and self.failed >= FAILED_SHARE * self.ended


def _later(a: datetime | None, b: datetime | None) -> datetime | None:
    return max((x for x in (a, b) if x), default=None)


async def read_facts(sm: async_sessionmaker[AsyncSession], now: datetime) -> Facts:
    ours = func.coalesce(Call.end_reason, "").in_(("technical", "vendor_credits"))
    theirs = or_(*(func.coalesce(Call.hangup_cause, "").ilike(p) for p in _THEIR_SIDE))
    failed = or_(ours, and_(Call.status == "failed", ~theirs))
    good = and_(Call.status == "completed", Call.answered_at.is_not(None), ~ours)
    recent = Call.ended_at >= now - WINDOW
    facts = Facts()
    async with sm() as s:
        orgs = list((await s.execute(select(Organization.id))).scalars())
    for org_id in orgs:
        async with sm() as s:
            await set_tenant(s, org_id=org_id)
            row = (
                await s.execute(
                    select(
                        func.count().filter(recent),
                        func.count().filter(recent, failed),
                        func.max(Call.ended_at).filter(good),
                    ).where(
                        Call.organization_id == org_id,
                        Call.queued_at >= now - timedelta(days=1),
                        Call.status.in_(("completed", "failed", "busy", "no_answer")),
                    )
                )
            ).one()
            analysed = await s.scalar(
                select(func.max(CallAnalysis.analysed_at)).where(
                    CallAnalysis.organization_id == org_id,
                    CallAnalysis.source == "llm",
                    CallAnalysis.status == "done",
                )
            )
        facts.ended += int(row[0])
        facts.failed += int(row[1])
        facts.talked_at = _later(facts.talked_at, row[2])
        facts.analysed_at = _later(facts.analysed_at, analysed)
    return facts


def _mail(kind: str, settings: ApiSettings, facts: Facts) -> tuple[str, str]:
    if kind == CALLS:
        subject = "Vakta: many calls are failing"
        text = (
            f"In the last 30 minutes {facts.failed} of {facts.ended} calls failed for a "
            "technical reason.\n\nWhat to do: on the server run scripts/prod/smoke.sh. The "
            'lines that say FAIL show where to look. Then docs/runbooks/provider-outage.md, "Many '
            'calls are failing".'
        )
    else:
        vendor, problem = kind.split(":")
        subject = f"Vakta: {VENDORS[vendor]} {WHAT[problem]}"
        do = (
            "add credits in their dashboard, and switch on automatic top-up if they offer it."
            if problem == "credits"
            else "make a new key in their dashboard and put it in the settings file."
        )
        text = (
            f"{VENDORS[vendor]} {WHAT[problem]}. Calls fail or stay silent until this is "
            f"solved.\n\nWhat to do: {do} The steps are in docs/runbooks/provider-outage.md, "
            '"An alarm email came".'
        )
    return subject, f"{text}\n\n{settings.web_base_url}/admin\n\nVakta"


async def _tell(sender: EmailSender, settings: ApiSettings, subject: str, text: str) -> bool:
    sent = [
        await sender.send(EmailMessage(email, subject, text))
        for email in sorted(settings.platform_admin_set)
    ]
    return any(sent)


def _text(value: Any) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


async def _all(redis: Redis, key: str) -> dict[str, int]:
    return {_text(k): int(v) for k, v in (await redis.hgetall(key)).items()}


async def check_alarms(
    sm: async_sessionmaker[AsyncSession],
    redis: Redis,
    sender: EmailSender,
    settings: ApiSettings,
    now: datetime | None = None,
) -> list[str]:
    """One look, every five minutes (beat). Returns what was mailed, for the log."""
    at = now or datetime.now(UTC)
    facts = await read_facts(sm, at)
    seen = await _all(redis, SEEN)
    if facts.failing:
        seen[CALLS] = int(at.timestamp())
        await redis.hset(SEEN, CALLS, seen[CALLS])
    opened = await _all(redis, OPEN)
    mailed = []
    for kind, last in seen.items():
        worked = facts.analysed_at if kind.startswith("claude") else facts.talked_at
        solved = worked is not None and worked.timestamp() > last
        if kind == CALLS and facts.failing:
            solved = False
        if solved and kind in opened:
            what = "calls work" if kind == CALLS else f"{VENDORS[kind.split(':')[0]]} works"
            subject = f"Vakta: {what} again"
            if await _tell(sender, settings, subject, f"{subject}. Nothing left to do."):
                await redis.hdel(OPEN, kind)
                await redis.hdel(SEEN, kind)
                mailed.append(f"{kind} solved")
        elif not solved and at.timestamp() - last <= FRESH_S:
            if not await redis.set(MAILED + kind, "1", nx=True, ex=QUIET_S):
                continue
            if await _tell(sender, settings, *_mail(kind, settings, facts)):
                await redis.hset(OPEN, kind, int(at.timestamp()))
                mailed.append(kind)
            else:  # the mail server did not take it: try again next time
                await redis.delete(MAILED + kind)
    return mailed
