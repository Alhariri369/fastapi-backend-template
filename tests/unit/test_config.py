"""Unit tests for application configuration validation."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings

VALID_PROD_SECRET = "a-very-strong-production-secret-key-with-plenty-of-entropy"


def _clear_settings_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Isolate tests from host environment variables and repository `.env`."""
    monkeypatch.chdir(tmp_path)
    for field_name in Settings.model_fields:
        monkeypatch.delenv(field_name, raising=False)
        monkeypatch.delenv(field_name.lower(), raising=False)


def test_default_sqlite_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Default settings target a local SQLite database for zero-Docker dev."""
    _clear_settings_env(monkeypatch, tmp_path)
    settings = Settings()

    assert settings.ENVIRONMENT == "development"
    assert settings.DATABASE_URL == "sqlite+aiosqlite:///./dev.db"
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.EMAIL_BACKEND == "console"
    assert settings.DOCS_ENABLED is True
    assert settings.CORS_ORIGINS == ["http://localhost:3000", "http://localhost:8000"]


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("https://a.example, https://b.example , ", ["https://a.example", "https://b.example"]),
        (
            '["https://one.example", "https://two.example", "  "]',
            ["https://one.example", "https://two.example"],
        ),
        ("", []),
        ("   ", []),
        (
            ["https://x.example", " ", "https://y.example"],
            ["https://x.example", "https://y.example"],
        ),
    ],
)
def test_cors_origins_parsing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    raw_value: object,
    expected: list[str],
) -> None:
    """CORS_ORIGINS accepts comma-separated strings, JSON arrays, lists, or blank strings."""
    _clear_settings_env(monkeypatch, tmp_path)
    settings = Settings(CORS_ORIGINS=raw_value)  # type: ignore[arg-type]
    origins = settings.CORS_ORIGINS
    assert origins == expected


@pytest.mark.parametrize("bad_value", ['{"not": "a-list"}', 123])
def test_cors_origins_rejects_invalid_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bad_value: object,
) -> None:
    """Invalid CORS_ORIGINS shapes fail validation immediately."""
    _clear_settings_env(monkeypatch, tmp_path)
    with pytest.raises(ValidationError):
        Settings(CORS_ORIGINS=bad_value)  # type: ignore[arg-type]


@pytest.mark.parametrize("env", ["staging", "production"])
def test_non_dev_rejects_default_or_short_secret(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    env: Literal["staging", "production"],
) -> None:
    """Staging and production reject default 'change-me' and short secret keys."""
    _clear_settings_env(monkeypatch, tmp_path)

    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(ENVIRONMENT=env)

    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(ENVIRONMENT=env, SECRET_KEY=SecretStr("too-short"))

    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            ENVIRONMENT=env,
            SECRET_KEY=SecretStr("prefix-change-me-still-insecure-even-if-long-enough"),
        )


def test_valid_production_config_passes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Production configuration succeeds with a strong secret and valid SMTP settings."""
    _clear_settings_env(monkeypatch, tmp_path)
    settings = Settings(
        ENVIRONMENT="production",
        SECRET_KEY=SecretStr(VALID_PROD_SECRET),
        EMAIL_BACKEND="smtp",
        SMTP_HOST="smtp.example.com",
    )

    assert settings.ENVIRONMENT == "production"
    assert settings.SECRET_KEY.get_secret_value() == VALID_PROD_SECRET
    assert settings.SMTP_HOST == "smtp.example.com"


@pytest.mark.parametrize("smtp_host", [None, "", "   "])
def test_smtp_backend_requires_host(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    smtp_host: str | None,
) -> None:
    """EMAIL_BACKEND='smtp' fails validation when SMTP_HOST is blank or unset."""
    _clear_settings_env(monkeypatch, tmp_path)
    with pytest.raises(ValidationError, match="SMTP_HOST"):
        Settings(EMAIL_BACKEND="smtp", SMTP_HOST=smtp_host)


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """get_settings returns a memoized Settings instance."""
    _clear_settings_env(monkeypatch, tmp_path)
    get_settings.cache_clear()
    try:
        first = get_settings()
        second = get_settings()
        assert first is second
    finally:
        get_settings.cache_clear()


def test_slow_request_threshold_is_optional_and_not_negative(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SLOW_REQUEST_THRESHOLD_MS defaults to None so no warning is logged, and refuses negatives."""
    _clear_settings_env(monkeypatch, tmp_path)
    assert Settings().SLOW_REQUEST_THRESHOLD_MS is None
    assert Settings(SLOW_REQUEST_THRESHOLD_MS=12.5).SLOW_REQUEST_THRESHOLD_MS == 12.5
    with pytest.raises(ValidationError, match="SLOW_REQUEST_THRESHOLD_MS"):
        Settings(SLOW_REQUEST_THRESHOLD_MS=-1)
