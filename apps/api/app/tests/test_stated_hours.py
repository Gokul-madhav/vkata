"""Opening hours read from an agent's text (appointments/stated_hours.py)."""

from __future__ import annotations

import pytest

from app.modules.appointments.service import CalendarSettings
from app.modules.appointments.stated_hours import differences, stated_hours

CALENDAR = CalendarSettings()  # Monday to Saturday 09:00-18:00
TEN_TO_EIGHT = ("10:00", "20:00")


@pytest.mark.parametrize(
    "text",
    [
        "Smile Care Dental, Kukatpally, Mon-Sat 10am to 8pm",
        "Open Monday to Saturday, 10 a.m. to 8 p.m. Closed on Sundays.",
        "We work 10:00 - 20:00, Monday through Saturday; Sunday closed.",
        "Timings: 10-8pm Mon to Sat",
        "Open 10 am to 8 pm.",
    ],
)
def test_reads_plain_statements(text: str) -> None:
    said = stated_hours([text], CALENDAR.hours)
    assert [said.get(d) for d in range(7)] == [TEN_TO_EIGHT] * 6 + [None]
    found = differences([text], CALENDAR)
    assert [(d.days, d.agent, d.calendar) for d in found] == [
        ([0, 1, 2, 3, 4, 5], "10:00-20:00", "09:00-18:00")
    ]


def test_every_day_has_its_own_hours() -> None:
    said = stated_hours(["Open Mon-Fri 9am to 6pm, Saturday 10am to 2pm."], CALENDAR.hours)
    assert said[0] == ("09:00", "18:00") and said[5] == ("10:00", "14:00") and said[6] is None
    assert [d.days for d in differences(["Open daily 9am to 6pm"], CALENDAR)] == [[6]]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Cleaning costs 800 to 1200 rupees.",
        "Open Mon-Sat 10am to 1pm and Mon-Sat 5pm to 8pm.",  # split: one range can't say it
        "Weekend batches Saturday 7am to 9am.",
        "Lunch break Monday to Saturday 1pm to 2pm.",
        "Dr Rao is available Monday 5pm to 8pm.",
        "Site visits: Sunday 10am to 1pm.",
        "Open 24 hours, 7 days a week.",
        "Closed on public holidays.",
        "Open Monday to Saturday, 9:15 am to 6 pm.",  # a quarter of an hour is no difference
        "Closed on Sunday.",
    ],
)
def test_no_warning_when_it_is_the_same_or_not_clear(text: str) -> None:
    assert differences([text], CALENDAR) == []


def test_no_warning_when_the_agent_does_not_book() -> None:
    off = CALENDAR.model_copy(update={"agent_booking": False})
    assert differences(["Open Mon-Sat 10am to 8pm"], off) == []
