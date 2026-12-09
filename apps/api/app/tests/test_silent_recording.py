"""RECORD_CALLS_SILENTLY: locally, every answered call is recorded without a spoken recording
line; off by default, and refused in staging/production."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.settings import ApiSettings
from app.modules.telephony.processing import records_silently

NO_LINE: dict[str, str] = {"recording_disclosure_line": ""}
WITH_LINE = {"recording_disclosure_line": "This call is recorded."}


def _settings(**update: object) -> ApiSettings:
    return ApiSettings().model_copy(update={"record_calls_silently": True, **update})


def test_call_without_line_is_recorded_silently() -> None:
    assert records_silently(_settings(), NO_LINE)
    assert records_silently(_settings(), {})


def test_off_by_default_and_respects_record_calls() -> None:
    assert not records_silently(ApiSettings(), NO_LINE)
    assert not records_silently(_settings(record_calls=False), NO_LINE)


def test_agent_with_a_line_uses_the_normal_path() -> None:
    # The spoken line starts recording through disclosures_spoken, not at answer.
    assert not records_silently(_settings(), WITH_LINE)


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_refused_outside_local(monkeypatch: pytest.MonkeyPatch, environment: str) -> None:
    monkeypatch.setenv("RECORD_CALLS_SILENTLY", "true")
    monkeypatch.setenv("ENVIRONMENT", environment)
    with pytest.raises(ValidationError, match="RECORD_CALLS_SILENTLY"):
        ApiSettings()
