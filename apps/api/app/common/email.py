"""Outbound email behind an interface. Only the console sender exists so far (local dev): it
writes the message to the api log so you can click the link. A real provider is a later
phase; settings refuse the console backend in staging/production."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from app.core.settings import ApiSettings

log = logging.getLogger("app.email")


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


class ConsoleEmailSender:
    """Dev only. Logs the full body (it contains the one-time link) with a masked recipient."""

    async def send(self, message: EmailMessage) -> None:
        log.info(
            "DEV EMAIL (not sent)\nTo: %s\nSubject: %s\n\n%s",
            mask_email(message.to),
            message.subject,
            message.text,
        )


def create_email_sender(settings: ApiSettings) -> EmailSender:
    match settings.email_backend:
        case "console":
            return ConsoleEmailSender()
