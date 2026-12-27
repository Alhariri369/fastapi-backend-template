"""Unit tests for email backends and factory selection."""

from __future__ import annotations

from email.message import EmailMessage
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.email import ConsoleEmailService, SMTPEmailService, create_email_service


async def test_console_email_service_runs_cleanly() -> None:
    """ConsoleEmailService logs reset emails without raising errors."""
    service = ConsoleEmailService()
    await service.send_password_reset_email(
        to_email="alice@example.com",
        full_name="Alice",
        reset_url="https://app.example/reset-password?token=secret-token-123",
        token="secret-token-123",
    )


def test_smtp_email_service_requires_host() -> None:
    """Constructing SMTPEmailService without SMTP_HOST raises ValueError."""
    settings = Settings(ENVIRONMENT="test", EMAIL_BACKEND="console", SMTP_HOST=None)
    with pytest.raises(ValueError, match="SMTP_HOST"):
        SMTPEmailService(settings)


@pytest.mark.parametrize(
    ("port", "use_tls_flag", "expected_implicit_tls", "expected_start_tls"),
    [
        (587, True, False, True),
        (465, True, True, False),
        (1025, False, False, False),
    ],
)
async def test_smtp_email_service_sends_multipart_message_with_tls_flags(
    monkeypatch: pytest.MonkeyPatch,
    port: int,
    use_tls_flag: bool,
    expected_implicit_tls: bool,
    expected_start_tls: bool,
) -> None:
    """SMTPEmailService calls aiosmtplib.send with expected message and TLS flags."""
    send_mock = AsyncMock()
    monkeypatch.setattr("app.core.email.aiosmtplib.send", send_mock)

    settings = Settings(
        ENVIRONMENT="test",
        EMAIL_BACKEND="smtp",
        SMTP_HOST="smtp.example.com",
        SMTP_PORT=port,
        SMTP_USER="mailer",
        SMTP_PASSWORD=SecretStr("smtp-secret"),
        SMTP_FROM_EMAIL="noreply@example.com",
        SMTP_FROM_NAME="Acme API",
        SMTP_USE_TLS=use_tls_flag,
    )
    service = SMTPEmailService(settings)
    reset_url = "https://acme.example/reset?token=tok_abc&x=1"
    await service.send_password_reset_email(
        to_email="bob@example.com",
        full_name="   ",
        reset_url=reset_url,
        token="tok_abc",
    )

    send_mock.assert_awaited_once()
    args, kwargs = send_mock.call_args
    assert len(args) == 1
    message = args[0]
    assert isinstance(message, EmailMessage)
    assert message["To"] == "bob@example.com"
    assert message["From"] == "Acme API <noreply@example.com>"
    assert message["Subject"] == "Reset your password"

    plain_part = message.get_body(preferencelist=("plain",))
    html_part = message.get_body(preferencelist=("html",))
    assert plain_part is not None
    assert html_part is not None
    plain_text = plain_part.get_content()
    html_text = html_part.get_content()
    assert isinstance(plain_text, str)
    assert isinstance(html_text, str)
    assert "Hi there," in plain_text
    assert reset_url in plain_text
    assert "tok_abc&amp;x=1" in html_text

    assert kwargs["hostname"] == "smtp.example.com"
    assert kwargs["port"] == port
    assert kwargs["username"] == "mailer"
    assert kwargs["password"] == "smtp-secret"
    assert kwargs["use_tls"] is expected_implicit_tls
    assert kwargs["start_tls"] is expected_start_tls


def test_create_email_service_selects_backend() -> None:
    """create_email_service chooses ConsoleEmailService or SMTPEmailService."""
    console_settings = Settings(ENVIRONMENT="test", EMAIL_BACKEND="console")
    assert isinstance(create_email_service(console_settings), ConsoleEmailService)

    smtp_settings = Settings(
        ENVIRONMENT="test",
        EMAIL_BACKEND="smtp",
        SMTP_HOST="mail.example.com",
    )
    assert isinstance(create_email_service(smtp_settings), SMTPEmailService)
