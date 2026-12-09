"""Browser voice-test tickets (Phase 6). The api stores the agent's runtime config under a random
single-use ticket; the voice-engine claims it (GETDEL) when the browser connects."""

from __future__ import annotations

import secrets

TEST_TICKET_PREFIX = "voice-test:v1:"


def new_test_ticket() -> str:
    return secrets.token_urlsafe(32)
