# ADR-0003: Dual Database Support (PostgreSQL & SQLite)

- **Status**: Accepted
- **Date**: 2026-12-27

## Context

Requiring Docker and PostgreSQL just to boot a backend template creates friction for beginners, students, hackathon teams, and fast local experimentation. At the same time, real deployments and small-to-medium companies rely on **PostgreSQL** for concurrency, indexing, and operational maturity—and SQLite-only templates often break the first time someone deploys to Postgres.

## Decision

We support **both SQLite (`aiosqlite`) and PostgreSQL 16 (`asyncpg`)** using a single codebase and migration history:

- **Default local `.env.example`**: `DATABASE_URL=sqlite+aiosqlite:///./dev.db` for 30-second zero-Docker startup.
- **Docker Compose (`docker-compose.yml`)**: `postgres:16-alpine` via `postgresql+asyncpg://...`.
- **Portable column types** in `src/app/db/base.py` and all modules:
  - `Uuid(as_uuid=True)` instead of Postgres-only `UUID`
  - `TZDateTime` `TypeDecorator` normalizing bound/returned timestamps to UTC
  - `Enum(..., native_enum=False, length=32)` instead of Postgres-only `CREATE TYPE` enums
- **Engine tuning** in `src/app/db/session.py`:
  - SQLite: `connect_args={"check_same_thread": False}`, no pool size arguments, and a `connect` listener executing `PRAGMA foreign_keys=ON`
  - PostgreSQL: `pool_pre_ping=True`, `pool_size`, and `max_overflow`
- **Alembic migrations** in `alembic/env.py`: automatically enables `render_as_batch=True` when running on SQLite so schema alterations succeed cleanly.
- **CI matrix**: runs Alembic upgrade/downgrade/upgrade and the pytest suite against **both** SQLite (Python 3.11 & 3.12) and PostgreSQL 16.

## Consequences

### Positive
- Zero-Docker onboarding: `make setup && make migrate && make dev` works in under 30 seconds.
- Fast local unit/integration tests with SQLite.
- Confidence in production: CI validates migrations and queries against real PostgreSQL 16.

### Negative / Tradeoffs
- We avoid engine-specific features (e.g., Postgres `JSONB`, `ARRAY`, partial indexes, or `ILIKE` nuances) in the shared core modules so compatibility stays intact. Teams who commit exclusively to PostgreSQL can opt into those features inside their own modules.
- Maintaining `TZDateTime` and `render_as_batch=True` adds a small amount of glue code in `src/app/db/base.py` and `alembic/env.py`.

## Alternatives Considered

- **PostgreSQL only**: Simplifies dialect-specific features, but forces every contributor and beginner to run Docker or manage a local Postgres service before their first run.
- **SQLite only**: Zero setup, but unsuitable as a default migration target for multi-worker production APIs.
