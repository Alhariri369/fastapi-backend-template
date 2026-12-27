"""Idempotent CLI script to bootstrap an initial admin user from settings."""

from __future__ import annotations

import asyncio

import structlog
from sqlalchemy import select

import app.db.models  # noqa: F401 - ensure all ORM relationships are configured
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import create_engine_from_url, create_session_factory

logger = structlog.get_logger(__name__)


async def seed_admin(settings: Settings | None = None) -> bool:
    """Create the initial admin user if configured and not already present.

    Returns True when a new admin user was created, or False when skipped.
    """
    active_settings = settings or get_settings()
    email_raw = active_settings.FIRST_ADMIN_EMAIL
    password_secret = active_settings.FIRST_ADMIN_PASSWORD

    if not email_raw or not email_raw.strip() or password_secret is None:
        logger.info("seed_admin_skipped", reason="FIRST_ADMIN_EMAIL or FIRST_ADMIN_PASSWORD unset")
        return False

    password = password_secret.get_secret_value()
    if not password:
        logger.info("seed_admin_skipped", reason="FIRST_ADMIN_PASSWORD is empty")
        return False

    email = email_raw.strip().lower()

    # Imported lazily so ORM models stay decoupled during initial scaffolding.
    from app.modules.users.models import User, UserRole

    engine = create_engine_from_url(
        active_settings.DATABASE_URL,
        echo=active_settings.DB_ECHO,
        pool_size=active_settings.DB_POOL_SIZE,
        max_overflow=active_settings.DB_MAX_OVERFLOW,
    )
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            result = await session.execute(select(User).where(User.email == email))
            existing_user = result.scalar_one_or_none()
            if existing_user is not None:
                logger.info("seed_admin_exists", email=email)
                return False

            admin_user = User(
                email=email,
                full_name=active_settings.FIRST_ADMIN_FULL_NAME,
                hashed_password=hash_password(password),
                role=UserRole.ADMIN,
                is_active=True,
            )
            session.add(admin_user)
            await session.commit()
            logger.info("seed_admin_created", email=email)
            return True
    finally:
        await engine.dispose()


def main() -> None:
    """Configure logging and execute the async admin seeder."""
    settings = get_settings()
    configure_logging(settings)
    asyncio.run(seed_admin(settings))


if __name__ == "__main__":
    main()
