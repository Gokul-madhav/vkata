"""Opening hours written in an agent's text, compared with the booking calendar.

The calendar is the truth: it decides what can be booked. This only reads plain statements
("Mon-Sat 10am to 8pm, closed on Sunday") so that the owner can be told when the text says
something else. Anything unclear (two ranges for one day, lunch breaks, class times) is no
statement, because a wrong warning is worse than none.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Iterator, Sequence
from datetime import time

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.appointments.service import (
    SETTINGS_KEY,
    CalendarSettings,
    DayHours,
    load_org,
    save_settings,
    settings_of,
)

TOLERANCE_MIN = 30  # a smaller difference is not worth a warning

_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY = r"(?:mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday|s|rs|r)?s?\b"
_TO = r"\s*(?:to|till|until|through|-|\u2013|\u2014)\s*"
_TIME = r"(\d{1,2})(?:[:.](\d\d))?\s*(am|pm)?\b"
_TOKEN = re.compile(
    rf"(?P<span>\b({_DAY}){_TO}({_DAY}))"
    r"|(?P<all>\b(?:every ?day|daily|all (?:7|seven) days|(?:7|seven) days a week)\b)"
    r"|(?P<weekdays>\bweekdays\b)|(?P<weekend>\bweekends?\b)"
    rf"|(?P<day>\b{_DAY})"
    r"|(?P<closed>\b(?:closed|holiday)\b)"
    rf"|(?P<range>\b{_TIME}{_TO}{_TIME})"
)
_ABOUT_HOURS = re.compile(r"\b(?:open|opens|hours|timings?|closed|available|working)\b")
_SOMETHING_ELSE = re.compile(
    r"\b(?:lunch|break|deliver\w*|emergency|class(?:es)?|batch(?:es)?|visits?|visiting|offers?|"
    r"discounts?|sale|doctor|dr|parking|tours?|demos?|call(?:s|ed)? (?:between|only|back)|except)\b"
)

Hours = tuple[str, str] | None  # None = closed


class HoursDifference(BaseModel):
    days: list[int]  # 0 = Monday
    agent: str  # "10:00-20:00"; "" = closed
    calendar: str


class _Stated(BaseModel):
    days: dict[int, tuple[str, str] | None] = {}
    any_day: tuple[str, str] | None = None  # "open 10am to 8pm", no days named


def _minutes(hour: str, minute: str | None, half: str | None) -> int | None:
    h, m = int(hour), int(minute or 0)
    if h > 23 or m > 59 or (half and not 1 <= h <= 12):
        return None
    if half:
        h = h % 12 + (12 if half == "pm" else 0)
    return h * 60 + m


def _range(m: re.Match[str]) -> tuple[str, str] | None:
    h1, m1, half1, h2, m2, half2 = m.groups()[-6:]
    if not half1 and not half2 and not (m1 and m2):
        return None  # "10 to 20" may be anything
    if half2 and not half1:
        half1 = half2
        first, last = _minutes(h1, m1, half1), _minutes(h2, m2, half2)
        if first is not None and last is not None and first >= last:
            half1 = "am"
    start, end = _minutes(h1, m1, half1), _minutes(h2, m2, half2)
    if start is None or end is None:
        return None
    if not half2 and end <= start:
        end += 12 * 60  # "9:30 - 6:30"
    if not start < end < 24 * 60:
        return None
    return f"{start // 60:02d}:{start % 60:02d}", f"{end // 60:02d}:{end % 60:02d}"


def _days(m: re.Match[str]) -> set[int]:
    if m["all"]:
        return set(range(7))
    if m["weekdays"]:
        return set(range(5))
    if m["weekend"]:
        return {5, 6}
    if m["span"]:
        first, last = (_NAMES.index(d[:3]) for d in (m.group(2), m.group(3)))
        return {(first + i) % 7 for i in range((last - first) % 7 + 1)}
    return {_NAMES.index(m["day"][:3])}


def _pairs(tokens: list[re.Match[str]]) -> Iterator[tuple[set[int], re.Match[str]]]:
    """Each time range or "closed" with its days: the ones before it, else right after it."""
    marks = [bool(t["range"] or t["closed"]) for t in tokens]
    waiting: set[int] = set()
    skip = 0
    for i, token in enumerate(tokens):
        if not marks[i]:
            if i >= skip:
                waiting |= _days(token)
            continue
        if not waiting:  # "10am to 8pm, Monday to Saturday"
            skip = i + 1
            while skip < len(tokens) and not marks[skip]:
                waiting |= _days(tokens[skip])
                skip += 1
        yield waiting, token
        waiting = set()


def _about_hours(sentence: str, tokens: list[re.Match[str]]) -> bool:
    if _SOMETHING_ELSE.search(sentence) or not any(t["range"] or t["closed"] for t in tokens):
        return False
    return bool(_ABOUT_HOURS.search(sentence)) or not all(t["range"] for t in tokens)


def _read(text: str) -> _Stated | None:
    """None: nothing said about hours, or it is not clear."""
    text = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", text.casefold())
    out = _Stated()
    for sentence in re.split(r"[.!?;\n]+(?=\s|$)", text):
        tokens = list(_TOKEN.finditer(sentence))
        if not _about_hours(sentence, tokens):
            continue
        for days, token in _pairs(tokens):
            hours = _range(token) if token["range"] else None
            if token["range"] and hours is None:
                return None
            if not days and hours:
                if out.any_day not in (None, hours):
                    return None
                out.any_day = hours
            if any(out.days.get(day, hours) != hours for day in days):
                return None  # split shifts, or two answers: not ours to choose
            out.days.update(dict.fromkeys(days, hours))
    return out if out.days or out.any_day else None


def stated_hours(texts: Iterable[str], calendar: Sequence[DayHours]) -> dict[int, Hours]:
    """What the texts say per day; days they say nothing about are left out."""
    said = _read("\n".join(texts))
    if said is None:
        return {}
    out: dict[int, Hours] = dict(said.days)
    if said.any_day:
        for day, hours in enumerate(calendar):
            if hours.open:
                out.setdefault(day, said.any_day)
    elif any(out.values()):  # "Monday to Friday": closed on the others
        for day in range(7):
            out.setdefault(day, None)
    return out


def _far(a: str, b: str) -> bool:
    x, y = time.fromisoformat(a), time.fromisoformat(b)
    return abs((x.hour - y.hour) * 60 + x.minute - y.minute) >= TOLERANCE_MIN


def differences(texts: Iterable[str], calendar: CalendarSettings) -> list[HoursDifference]:
    """Where an agent that can book says other hours than the calendar it books in."""
    if not calendar.agent_booking:
        return []
    found: dict[tuple[str, str], list[int]] = {}
    for day, hours in sorted(stated_hours(texts, calendar.hours).items()):
        own = calendar.hours[day]
        if hours is None and not own.open:
            continue
        if hours and own.open and not (_far(hours[0], own.start) or _far(hours[1], own.end)):
            continue
        said = "-".join(hours) if hours else ""
        found.setdefault((said, f"{own.start}-{own.end}" if own.open else ""), []).append(day)
    return [HoursDifference(days=d, agent=a, calendar=c) for (a, c), d in found.items()]


async def fill_calendar(
    session: AsyncSession, org_id: uuid.UUID, texts: Iterable[str]
) -> tuple[CalendarSettings, CalendarSettings] | None:
    """Take over the hours of a business that never saved its own: (before, after)."""
    org = await load_org(session, org_id)
    if SETTINGS_KEY in (org.settings or {}):
        return None
    now = settings_of(org)
    said = stated_hours(texts, now.hours)
    if not any(said.values()):
        return None
    hours = [
        now.hours[day]
        if day not in said
        else DayHours(open=True, start=h[0], end=h[1])
        if (h := said[day])
        else DayHours(open=False)
        for day in range(7)
    ]
    after = now.model_copy(update={"hours": hours})
    return await save_settings(session, org_id, after), after
