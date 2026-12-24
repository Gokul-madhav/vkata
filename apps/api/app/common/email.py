"""Outbound email behind an interface (EMAIL_BACKEND).

- console (local dev): writes the message to the api log so you can click the link. Settings
  refuse it in staging/production.
- smtp: any mail provider (SMTP_HOST, SMTP_USER, SMTP_PASSWORD). A message that can't be sent is
  logged as an error (without the address or the link) and never breaks the request: the person
  can ask for it again.

Try it: `docker compose exec api python -m app.common.email you@example.com`
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import sys
from dataclasses import dataclass
from email.message import EmailMessage as MimeMessage
from typing import Protocol

from app.core.settings import ApiSettings, get_settings

log = logging.getLogger("app.email")


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> bool:
        """False: the mail server did not take it (already logged)."""
        ...


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


class ConsoleEmailSender:
    """Dev only. Logs the full body (it contains the one-time link) with a masked recipient."""

    async def send(self, message: EmailMessage) -> bool:
        log.info(
            "DEV EMAIL (not sent)\nTo: %s\nSubject: %s\n\n%s",
            mask_email(message.to),
            message.subject,
            message.text,
        )
        return True


class SmtpEmailSender:
    def __init__(self, settings: ApiSettings) -> None:
        self._s = settings

    def deliver(self, message: EmailMessage) -> None:
        """Blocking; raises smtplib.SMTPException or OSError."""
        s = self._s
        mime = MimeMessage()
        mime["From"], mime["To"], mime["Subject"] = s.email_from, message.to, message.subject
        mime.set_content(message.text)
        context = ssl.create_default_context()
        server: smtplib.SMTP
        if s.smtp_port == 465:  # TLS from the first byte
            server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15)
        with server:
            if s.smtp_port != 465:
                server.starttls(context=context)  # never send the password in the clear
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password.get_secret_value())
            server.send_message(mime)

    async def send(self, message: EmailMessage) -> bool:
        try:
            await asyncio.to_thread(self.deliver, message)
        except (smtplib.SMTPException, OSError) as e:
            log.error("email not sent", extra={"reason": type(e).__name__})
            return False
        return True


def create_email_sender(settings: ApiSettings) -> EmailSender:
    match settings.email_backend:
        case "console":
            return ConsoleEmailSender()
        case "smtp":
            return SmtpEmailSender(settings)


if __name__ == "__main__":
    SmtpEmailSender(get_settings()).deliver(
        EmailMessage(sys.argv[1], "Vakta test email", "Email sending works.")
    )
    print("sent")
