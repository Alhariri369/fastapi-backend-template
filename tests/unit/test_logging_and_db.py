"""Unit tests for logging setup, TZDateTime handling, and engine helpers."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta, timezone
from typing import Literal, cast

import pytest
from pydantic import SecretStr
from sqlalchemy.engine import Dialect

from app.core.config import Settings
from app.core.exceptions import (
    UnauthorizedError,
    _make_json_safe,
    _sanitize_validation_errors,
    _status_title,
)
from app.core.logging import configure_logging
from app.db.base import TZDateTime
from app.db.session import create_engine_from_url


@pytest.mark.parametrize(
    ("env", "log_format", "log_level"),
    [
        ("development", "auto", "DEBUG"),
        ("production", "auto", "INFO"),
        ("test", "json", "WARNING"),
        ("test", "console", "NOT_A_REAL_LEVEL"),
    ],
)
def test_configure_logging_modes(
    env: Literal["development", "staging", "production", "test"],
    log_format: Literal["auto", "console", "json"],
    log_level: str,
) -> None:
    """configure_logging configures root logging for console and JSON modes."""
    settings = Settings(
        ENVIRONMENT=env,
        LOG_FORMAT=log_format,
        LOG_LEVEL=log_level,
        SECRET_KEY=SecretStr("a-valid-secret-key-with-at-least-thirty-two-chars"),
    )
    configure_logging(settings)
    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert root.level in {logging.DEBUG, logging.INFO, logging.WARNING}


def test_tz_datetime_normalizes_bind_and_result() -> None:
    """TZDateTime handles None, naive datetimes, and non-UTC timezone offsets."""
    col = TZDateTime()
    dialect = cast(Dialect, None)  # Unused by TZDateTime.
    naive = datetime(2027, 1, 2, 3, 4, 5)
    plus_three = datetime(2027, 1, 2, 6, 4, 5, tzinfo=timezone(timedelta(hours=3)))

    assert col.process_bind_param(None, dialect) is None
    assert col.process_result_value(None, dialect) is None

    bound_naive = col.process_bind_param(naive, dialect)
    assert bound_naive == datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)

    bound_offset = col.process_bind_param(plus_three, dialect)
    assert bound_offset == datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)

    loaded_naive = col.process_result_value(naive, dialect)
    assert loaded_naive == datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)

    loaded_offset = col.process_result_value(plus_three, dialect)
    assert loaded_offset == datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)


async def test_create_engine_from_url_postgres_branch() -> None:
    """create_engine_from_url builds a pooled async engine for non-SQLite URLs."""
    engine = create_engine_from_url(
        "postgresql+asyncpg://user:pass@localhost:5432/testdb",
        pool_size=3,
        max_overflow=2,
    )
    try:
        assert engine.dialect.name == "postgresql"
    finally:
        await engine.dispose()


def test_exception_helpers_edge_cases() -> None:
    """Exception helpers handle custom headers, bytes, sets, unknown status codes, and strings."""
    err = UnauthorizedError("Denied", headers={"X-Auth-Reason": "expired"})
    assert err.headers == {"WWW-Authenticate": "Bearer", "X-Auth-Reason": "expired"}

    assert _make_json_safe(b"raw-bytes") == "raw-bytes"
    assert _make_json_safe({"items": {1}}) == {"items": [1]}
    assert _make_json_safe(ValueError("boom")) == "boom"
    assert _sanitize_validation_errors(["plain-error"]) == [{"msg": "plain-error"}]
    assert _status_title(599) == "HTTP Error"
