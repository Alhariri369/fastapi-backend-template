# Recipe: Redis & Background Jobs with ARQ

Sending slow emails, generating PDFs, or calling flaky third-party webhooks inside a FastAPI route blocks the caller and risks timeouts. For most small-to-medium Python backends, **[ARQ](https://arq-docs.helpmanual.io/)** (an async Redis-backed job queue) fits much more naturally than Celery—it reuses your existing `async` services, SQLAlchemy session factory, and `structlog` config.

---

## 1. Install ARQ

```bash
uv add arq
```

---

## 2. Add an Optional Redis Profile to `docker-compose.yml`

Just like `mailpit` uses `--profile mail`, keep Redis opt-in with a `worker` profile:

```yaml
services:
  redis:
    image: redis:7-alpine
    profiles: ["worker"]
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5

  worker:
    build: .
    profiles: ["worker"]
    command: ["arq", "app.worker.WorkerSettings"]
    env_file:
      - .env
    environment:
      DATABASE_URL: postgresql+asyncpg://postgres:postgres@postgres:5432/app
      REDIS_URL: redis://redis:6379/0
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    volumes:
      - ./src:/app/src

volumes:
  redis_data:
```

Start the API together with Redis and the ARQ worker:

```bash
docker compose --profile worker up --build
```

---

## 3. Add `REDIS_URL` to `src/app/core/config.py`

```python
REDIS_URL: str | None = None  # e.g. "redis://localhost:6379/0"
```

---

## 4. Create the Worker (`src/app/worker.py`)

```python
"""ARQ background worker reusing app settings, logging, and email service."""

from typing import Any

import structlog
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.email import create_email_service
from app.core.logging import configure_logging
from app.db.session import create_engine_from_url, create_session_factory

logger = structlog.get_logger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize shared resources once per worker process."""
    settings = get_settings()
    configure_logging(settings)
    engine = create_engine_from_url(
        settings.DATABASE_URL,
        echo=settings.DB_ECHO,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
    )
    ctx["settings"] = settings
    ctx["engine"] = engine
    ctx["session_factory"] = create_session_factory(engine)
    ctx["email_service"] = create_email_service(settings)
    logger.info("worker_started")


async def shutdown(ctx: dict[str, Any]) -> None:
    """Cleanly dispose database connections on worker stop."""
    await ctx["engine"].dispose()
    logger.info("worker_stopped")


async def send_password_reset_job(
    ctx: dict[str, Any],
    *,
    to_email: str,
    full_name: str,
    reset_url: str,
    token: str,
) -> None:
    """Send a password reset email outside the HTTP request cycle."""
    await ctx["email_service"].send_password_reset_email(
        to_email=to_email,
        full_name=full_name,
        reset_url=reset_url,
        token=token,
    )


class WorkerSettings:
    """ARQ worker configuration."""

    functions = [send_password_reset_job]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().REDIS_URL or "redis://localhost:6379/0")
    max_jobs = 10
    job_timeout = 60
```

---

## 5. Enqueue Jobs from FastAPI Lifespan

Inside `lifespan()` in `src/app/main.py`, initialize an optional ARQ pool when `settings.REDIS_URL` is configured:

```python
from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

redis_pool: ArqRedis | None = None
if resolved_settings.REDIS_URL:
    redis_pool = await create_pool(RedisSettings.from_dsn(resolved_settings.REDIS_URL))
app.state.redis_pool = redis_pool
```

Close it on shutdown (`if redis_pool is not None: await redis_pool.aclose()`).

Then in any service or router, enqueue work cleanly:

```python
await request.app.state.redis_pool.enqueue_job(
    "send_password_reset_job",
    to_email=user.email,
    full_name=user.full_name,
    reset_url=reset_url,
    token=token,
)
```

---

## 6. Good Background Job Candidates

- Password reset & verification emails
- Periodic cleanup of expired/revoked rows in `refresh_tokens` (via ARQ `cron_jobs`)
- Exporting CSV/PDF reports
- Sending outbound webhooks with retry/backoff
