"""Shared pytest fixtures supporting both SQLite and PostgreSQL backends."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.db.models import Base
from app.main import create_app
from app.modules.users.models import User, UserRole

TEST_SECRET_KEY = "test-secret-key-for-automated-tests-at-least-32-chars"
DEFAULT_TEST_PASSWORD = "StrongPassword123!"


@dataclass(frozen=True)
class SentPasswordResetEmail:
    """Captured password reset email emitted during tests."""

    to_email: str
    full_name: str
    reset_url: str
    token: str


class InMemoryEmailService:
    """Test double implementing ``EmailService`` that captures outgoing messages."""

    def __init__(self) -> None:
        self.sent_emails: list[SentPasswordResetEmail] = []

    async def send_password_reset_email(
        self,
        *,
        to_email: str,
        full_name: str,
        reset_url: str,
        token: str,
    ) -> None:
        """Record the password reset email instead of sending it over the network."""
        self.sent_emails.append(
            SentPasswordResetEmail(
                to_email=to_email,
                full_name=full_name,
                reset_url=reset_url,
                token=token,
            )
        )


class UserFactory(Protocol):
    """Typed callable signature for the ``user_factory`` fixture."""

    async def __call__(
        self,
        *,
        email: str | None = None,
        password: str = DEFAULT_TEST_PASSWORD,
        full_name: str = "Test User",
        role: UserRole = UserRole.USER,
        is_active: bool = True,
    ) -> User:
        """Create and persist a user account in the test database."""
        ...


def build_test_settings(
    database_url: str,
    *,
    docs_enabled: bool = True,
    environment: Literal["development", "staging", "production", "test"] = "test",
    slow_request_threshold_ms: float | None = None,
) -> Settings:
    """Build deterministic ``Settings`` isolated from host environment files."""
    return Settings(
        APP_NAME="Test FastAPI App",
        APP_VERSION="0.1.0-test",
        APP_DESCRIPTION="Test application instance.",
        ENVIRONMENT=environment,
        DEBUG=False,
        API_V1_PREFIX="/api/v1",
        DATABASE_URL=database_url,
        DB_POOL_SIZE=5,
        DB_MAX_OVERFLOW=5,
        DB_ECHO=False,
        SECRET_KEY=SecretStr(TEST_SECRET_KEY),
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=15,
        REFRESH_TOKEN_EXPIRE_DAYS=7,
        PASSWORD_RESET_TOKEN_EXPIRE_MINUTES=30,
        CORS_ORIGINS=["http://localhost:3000", "http://test"],
        LOG_LEVEL="WARNING",
        LOG_FORMAT="console",
        DOCS_ENABLED=docs_enabled,
        SLOW_REQUEST_THRESHOLD_MS=slow_request_threshold_ms,
        EMAIL_BACKEND="console",
        SMTP_HOST=None,
        PASSWORD_RESET_URL_BASE="http://test/reset-password",
    )


@pytest.fixture
def email_service() -> InMemoryEmailService:
    """Provide a fresh in-memory email service per test."""
    return InMemoryEmailService()


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    """Return ``TEST_DATABASE_URL`` when set, otherwise a per-test SQLite file URL."""
    env_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if env_url:
        return env_url
    db_file = tmp_path / "test.db"
    return f"sqlite+aiosqlite:///{db_file}"


@pytest.fixture
def settings(database_url: str) -> Settings:
    """Provide isolated test settings bound to the active test database URL."""
    return build_test_settings(database_url)


@pytest.fixture
async def app(
    settings: Settings,
    email_service: InMemoryEmailService,
) -> AsyncIterator[FastAPI]:
    """Create a FastAPI app with lifespan active and clean schema on the test loop."""
    fastapi_app = create_app(settings=settings, email_service=email_service)
    async with fastapi_app.router.lifespan_context(fastapi_app):
        engine: AsyncEngine = fastapi_app.state.engine
        is_sqlite = settings.DATABASE_URL.startswith("sqlite")
        async with engine.begin() as conn:
            if not is_sqlite:
                # Reset Postgres schema defensively in case a previous run exited early.
                await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        try:
            yield fastapi_app
        finally:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Provide an async HTTP client targeting the in-process ASGI app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


@pytest.fixture
async def db_session(app: FastAPI) -> AsyncIterator[AsyncSession]:
    """Yield an async database session bound to the test app's engine."""
    session_factory: async_sessionmaker[AsyncSession] = app.state.session_factory
    async with session_factory() as session:
        yield session


@pytest.fixture
def user_factory(db_session: AsyncSession) -> UserFactory:
    """Provide a helper that inserts users directly into the database."""

    async def _create_user(
        *,
        email: str | None = None,
        password: str = DEFAULT_TEST_PASSWORD,
        full_name: str = "Test User",
        role: UserRole = UserRole.USER,
        is_active: bool = True,
    ) -> User:
        resolved_email = (email or f"user-{uuid4().hex[:10]}@example.com").strip().lower()
        user = User(
            email=resolved_email,
            full_name=full_name,
            hashed_password=hash_password(password),
            role=role,
            is_active=is_active,
        )
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(user)
        return user

    return _create_user


@pytest.fixture
async def regular_user(user_factory: UserFactory) -> User:
    """Create a standard active user account."""
    return await user_factory(
        email="user@example.com",
        full_name="Regular User",
        role=UserRole.USER,
    )


@pytest.fixture
async def admin_user(user_factory: UserFactory) -> User:
    """Create an active administrator account."""
    return await user_factory(
        email="admin@example.com",
        full_name="Admin User",
        role=UserRole.ADMIN,
    )


@pytest.fixture
def user_headers(regular_user: User, settings: Settings) -> dict[str, str]:
    """Return Bearer authorization headers for ``regular_user``."""
    token, _ = create_access_token(
        subject=str(regular_user.id),
        role=regular_user.role.value,
        settings=settings,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers(admin_user: User, settings: Settings) -> dict[str, str]:
    """Return Bearer authorization headers for ``admin_user``."""
    token, _ = create_access_token(
        subject=str(admin_user.id),
        role=admin_user.role.value,
        settings=settings,
    )
    return {"Authorization": f"Bearer {token}"}
