#!/usr/bin/env bash
set -euo pipefail

export DB_WAIT_MAX_RETRIES="${DB_WAIT_MAX_RETRIES:-30}"
export DB_WAIT_INTERVAL_SECONDS="${DB_WAIT_INTERVAL_SECONDS:-2}"

echo "Waiting for database to accept connections..."
python - <<'PY'
import asyncio
import os
import sys
import time

from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import create_engine_from_url


async def check_db() -> None:
    settings = get_settings()
    engine = create_engine_from_url(settings.DATABASE_URL)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


def main() -> None:
    max_retries = int(os.environ.get("DB_WAIT_MAX_RETRIES", "30"))
    interval = float(os.environ.get("DB_WAIT_INTERVAL_SECONDS", "2"))

    for attempt in range(1, max_retries + 1):
        try:
            asyncio.run(check_db())
            print(f"Database is ready (attempt {attempt}/{max_retries}).")
            return
        except Exception as exc:  # noqa: BLE001
            print(
                f"Database not ready (attempt {attempt}/{max_retries}): {exc}",
                file=sys.stderr,
            )
            if attempt == max_retries:
                sys.exit(1)
            time.sleep(interval)


main()
PY

echo "Running database migrations..."
alembic upgrade head

echo "Running initial admin seed (no-op if unset or already present)..."
python scripts/seed_admin.py

echo "Prestart complete."
