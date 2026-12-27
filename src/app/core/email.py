"""Email service protocol with console (dev) and async SMTP backends."""

from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr
from html import escape
from typing import Protocol, cast

import aiosmtplib
import structlog
from fastapi import Request

from app.core.config import Settings

logger = structlog.get_logger(__name__)


class EmailService(Protocol):
    """Contract for transactional email delivery backends."""

    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        full_name: str,
        reset_url: str,
        token: str,
    ) -> None:
        """Send a password reset link to the given user."""
        ...


class ConsoleEmailService:
    """Development email backend that logs outgoing messages via structlog."""

    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        full_name: str,
        reset_url: str,
        token: str,
    ) -> None:
        """Log password reset details instead of sending a real email."""
        logger.info(
            "password_reset_email_console",
            to_email=to_email,
            full_name=full_name,
            reset_url=reset_url,
            token_prefix=token[:8],
        )


class SMTPEmailService:
    """Async SMTP email backend powered by `aiosmtplib`."""

    def __init__(self, settings: Settings) -> None:
        if not settings.SMTP_HOST:
            raise ValueError("SMTP_HOST must be set when using SMTPEmailService.")
        self._host = settings.SMTP_HOST
        self._port = settings.SMTP_PORT
        self._username = settings.SMTP_USER
        self._password = (
            settings.SMTP_PASSWORD.get_secret_value() if settings.SMTP_PASSWORD else None
        )
        self._from_email = settings.SMTP_FROM_EMAIL
        self._from_name = settings.SMTP_FROM_NAME
        self._use_tls = settings.SMTP_USE_TLS

    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        full_name: str,
        reset_url: str,
        token: str,
    ) -> None:
        """Send a multipart plain-text and HTML password reset email over SMTP."""
        _ = token  # Present on protocol for console/test backends.
        greeting = full_name.strip() or "there"
        escaped_greeting = escape(greeting)
        escaped_url = escape(reset_url, quote=True)
        message = EmailMessage()
        message["Subject"] = "Reset your password"
        message["From"] = formataddr((self._from_name, self._from_email))
        message["To"] = to_email

        plain_body = (
            f"Hi {greeting},\n\n"
            "We received a request to reset your password. Use the link below:\n\n"
            f"{reset_url}\n\n"
            "If you did not request this, you can safely ignore this email.\n"
        )
        html_body = (
            f"<p>Hi {escaped_greeting},</p>"
            "<p>We received a request to reset your password. "
            f'Use <a href="{escaped_url}">this link</a> to set a new password.</p>'
            "<p>If you did not request this, you can safely ignore this email.</p>"
        )
        message.set_content(plain_body)
        message.add_alternative(html_body, subtype="html")

        use_implicit_tls = self._use_tls and self._port == 465
        use_start_tls = self._use_tls and not use_implicit_tls

        await aiosmtplib.send(
            message,
            hostname=self._host,
            port=self._port,
            username=self._username,
            password=self._password,
            use_tls=use_implicit_tls,
            start_tls=use_start_tls,
        )
        logger.info("password_reset_email_sent", to_email=to_email, smtp_host=self._host)


def create_email_service(settings: Settings) -> EmailService:
    """Instantiate the configured email service backend."""
    if settings.EMAIL_BACKEND == "smtp":
        return SMTPEmailService(settings)
    return ConsoleEmailService()


def get_email_service(request: Request) -> EmailService:
    """FastAPI dependency returning the app-scoped `EmailService`."""
    return cast(EmailService, request.app.state.email_service)
