"""Customer-preference (DND) checks for promotional calls (compliance.md D, TCCCPR Schedule-II).

TRAI's preference register is scrubbed by the originating operator, and no sender-side lookup
API is available to us yet. Until one is, `FailClosedDnd` answers "unknown" for every number and
the gate refuses every promotional dial (`dnd_unverified`). Service and transactional calls
cannot be blocked by customer preference, so the gate never asks for them.
"""

from __future__ import annotations

from typing import Protocol

from app.modules.compliance.gate import DndStatus

# Schedule-II preference categories (verified against the 3rd Amendment gazette text).
CONTENT_CATEGORIES: dict[str, tuple[int, str]] = {
    "banking_financial": (1, "Banking, insurance, financial products, credit cards"),
    "real_estate": (2, "Real estate"),
    "education": (3, "Education"),
    "health": (4, "Health"),
    "consumer_goods": (5, "Consumer goods and automobiles"),
    "communication_entertainment": (6, "Communication, broadcasting, entertainment, IT"),
    "tourism": (7, "Tourism and leisure"),
    "food": (8, "Food and beverages"),
}


class DndChecker(Protocol):
    async def check(self, phone_e164: str, content_category: str | None) -> DndStatus: ...


class FailClosedDnd:
    """No lookup source: nothing is known to be clear, so promotional calls are refused."""

    async def check(self, phone_e164: str, content_category: str | None) -> DndStatus:
        return "unknown"


class StaticDnd:
    """Tests only: one answer for every number."""

    def __init__(self, status: DndStatus) -> None:
        self.status = status

    async def check(self, phone_e164: str, content_category: str | None) -> DndStatus:
        return self.status
