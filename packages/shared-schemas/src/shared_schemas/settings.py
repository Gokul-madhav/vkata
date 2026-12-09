"""Base settings every service extends. All values come from environment variables."""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "ci", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class BaseServiceSettings(BaseSettings):
    """Settings shared by api, worker and voice-engine.

    Unknown environment variables are ignored, so one `.env` can serve every service.
    """

    model_config = SettingsConfigDict(env_file=None, extra="ignore", frozen=True)

    environment: Environment = "local"
    log_level: LogLevel = "INFO"
    log_json: bool = True
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    request_id_header: str = "X-Request-ID"

    @property
    def sentry_enabled(self) -> bool:
        return bool(self.sentry_dsn)
