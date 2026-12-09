"""The call state machine's decision table (call-lifecycle.md section 1). Pure."""

from __future__ import annotations

import pytest

from app.modules.calls.state import ALLOWED, RANK, TERMINAL, decide

ORDER = ["queued", "validating", "initiating", "ringing", "answered", "in_progress"]


@pytest.mark.parametrize(
    ("current", "target"), [(c, t) for c, targets in ALLOWED.items() for t in targets]
)
def test_every_listed_transition_is_allowed_for_internal_sources(current: str, target: str) -> None:
    assert decide(current, target, "dispatcher") == (True, "")


@pytest.mark.parametrize("terminal", sorted(TERMINAL))
@pytest.mark.parametrize("target", ORDER + sorted(TERMINAL))
def test_terminal_states_never_change(terminal: str, target: str) -> None:
    ok, why = decide(terminal, target, "provider")
    assert not ok and why == "call already ended"


def test_older_states_are_ignored() -> None:
    assert decide("answered", "ringing", "provider") == (False, "out of order (older state)")
    assert decide("in_progress", "initiating", "dispatcher")[0] is False


def test_provider_facts_may_skip_ahead() -> None:
    assert decide("initiating", "completed", "provider") == (True, "")
    assert decide("initiating", "answered", "provider") == (True, "")
    assert decide("queued", "ringing", "provider") == (True, "")


def test_internal_sources_may_not_skip_ahead() -> None:
    ok, why = decide("queued", "initiating", "dispatcher")
    assert not ok and "not allowed" in why
    assert decide("initiating", "completed", "api")[0] is False


def test_validating_can_go_back_to_the_queue() -> None:
    assert decide("validating", "queued", "dispatcher") == (True, "")


def test_ranks_follow_the_documented_order() -> None:
    assert [RANK[s] for s in ORDER] == [0, 1, 2, 3, 4, 5]
    assert {RANK[s] for s in TERMINAL} == {9}


def test_unknown_status_is_an_error() -> None:
    with pytest.raises(ValueError, match="unknown call status"):
        decide("queued", "teleported", "provider")
