import json
import logging
import sys

import pytest
from pydantic import ValidationError

from shared_schemas.logging import (
    JsonFormatter,
    configure_logging,
    reset_request_id,
    set_request_id,
)
from shared_schemas.settings import BaseServiceSettings


def test_json_log_carries_request_id_and_extra_fields(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("test-svc", "INFO", json_output=True)
    token = set_request_id("req-123")
    try:
        logging.getLogger("x").info("hello", extra={"call_state": "queued"})
    finally:
        reset_request_id(token)
    line = capsys.readouterr().out.strip().splitlines()[-1]
    data = json.loads(line)
    assert data["msg"] == "hello"
    assert data["request_id"] == "req-123"
    assert data["service"] == "test-svc"
    assert data["call_state"] == "queued"


def test_formatter_includes_exception() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, "f", 1, "failed", None, sys.exc_info())
    out = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in out["exc"]


def test_settings_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("SENTRY_DSN", "")
    monkeypatch.setenv("ENVIRONMENT", "test")
    s = BaseServiceSettings()
    assert s.log_level == "DEBUG"
    assert s.environment == "test"
    assert s.sentry_enabled is False


def test_settings_reject_unknown_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "prod-ish")
    with pytest.raises(ValidationError):
        BaseServiceSettings()
