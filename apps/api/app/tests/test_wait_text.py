from __future__ import annotations

import pytest

from app.common.rate_limit import wait_text


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(1, "in a minute"), (60, "in a minute"), (61, "in 2 minutes"), (600, "in 10 minutes"),
     (3600, "in 60 minutes"), (3601, "in 2 hours"), (86_400, "in 24 hours")],
)  # fmt: skip
def test_a_limit_says_how_long_to_wait(seconds: int, text: str) -> None:
    assert wait_text(seconds) == text
