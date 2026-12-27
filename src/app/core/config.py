"""Application configuration loaded from environment variables and `.env`."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_MIN_SECRET_KEY_LENGTH = 32


class Settings(BaseSettings):
    """Typed runtime settings validated at application startup."""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    # Application metadata
    APP_NAME: str = "FastAPI Backend Template"
    APP_VERSION: str = "0.1.0"
    APP_DESCRIPTION: str = (
        "Production-ready pure-backend FastAPI template for small and medium projects."
    )
    ENVIRONMENT: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./dev.db"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_ECHO: bool = False

    # Security & JWT
    SECRET_KEY: SecretStr = SecretStr(
        "dev-only-change-me-in-production-at-least-32-characters-long"
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # HTTP / CORS
    # NoDecode lets the validator handle both comma-separated strings and JSON arrays.
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:8000"]
    )

    # Logging & API Docs
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["auto", "console", "json"] = "auto"
    DOCS_ENABLED: bool = True
    # Warn when a request takes at least this many milliseconds. None or 0 disables it.
    SLOW_REQUEST_THRESHOLD_MS: float | None = Field(default=None, ge=0)

    # Email
    EMAIL_BACKEND: Literal["console", "smtp"] = "console"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_FROM_EMAIL: str = "noreply@example.com"
    SMTP_FROM_NAME: str = "FastAPI Backend"
    SMTP_USE_TLS: bool = True
    PASSWORD_RESET_URL_BASE: str = "http://localhost:8000/reset-password"

    # Optional initial admin bootstrap (used by scripts/seed_admin.py)
    FIRST_ADMIN_EMAIL: str | None = None
    FIRST_ADMIN_PASSWORD: SecretStr | None = None
    FIRST_ADMIN_FULL_NAME: str = "Initial Admin"

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Accept either a JSON list or a comma-separated string of origins."""
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith(("[", "{")):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of strings.")
                return [str(origin).strip() for origin in parsed if str(origin).strip()]
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        raise ValueError("CORS_ORIGINS must be a list of strings or a comma-separated string.")

    @model_validator(mode="after")
    def validate_production_settings(self) -> Settings:
        """Fail fast on insecure secrets in staging/production or missing SMTP host."""
        if self.ENVIRONMENT in ("staging", "production"):
            secret = self.SECRET_KEY.get_secret_value()
            if len(secret) < _MIN_SECRET_KEY_LENGTH or "change-me" in secret.lower():
                raise ValueError(
                    "SECRET_KEY must be at least 32 characters and must not contain "
                    "'change-me' in staging or production environments."
                )

        if self.EMAIL_BACKEND == "smtp" and not (self.SMTP_HOST and self.SMTP_HOST.strip()):
            raise ValueError("SMTP_HOST must be configured when EMAIL_BACKEND is 'smtp'.")

        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached `Settings` instance for the current process."""
    return Settings()
