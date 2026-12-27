# Roadmap

`fastapi-backend-template` aims to stay **lean, modular, and beginner-friendly**—giving you everything most pure-backend APIs need without bloating the core with services you might not use.

Want to help shape what comes next? Pick an item below, open an issue to discuss it, or check [`CONTRIBUTING.md`](CONTRIBUTING.md) to submit your first PR!

---

## Shipped in v0.1.0

- [x] Pure-backend Python `>=3.11` `src/` layout (`src/app/`) managed by `uv` + `pyproject.toml` + `uv.lock`
- [x] Modular structure: `health`, `auth`, `users`, and `tasks` modules split into `models`, `schemas`, `repository`, `service`, and `router`
- [x] Dual database support: zero-Docker SQLite (`dev.db`, `PRAGMA foreign_keys=ON`, Alembic `render_as_batch=True`) and PostgreSQL 16 (`asyncpg`, pooling)
- [x] Async SQLAlchemy 2.0 + Pydantic v2 with portable `Uuid`, UTC `TZDateTime`, and non-native `Enum`
- [x] Complete Auth: Argon2 password hashing, JWT access tokens (15m), DB-backed hashed refresh tokens (7d) with rotation & family reuse detection, logout / logout-all, forgot & reset password, and `user`/`admin` RBAC
- [x] Console email logger default + async SMTP backend (`aiosmtplib`) + optional Mailpit Docker Compose profile
- [x] RFC 7807 `application/problem+json` error responses with `request_id` correlation
- [x] Pure ASGI `RequestIDMiddleware` and `SecurityHeadersMiddleware`, plus `structlog` console/JSON logging
- [x] Interactive docs: Swagger UI (`/docs`), ReDoc (`/redoc`), Scalar UI (`/scalar`), and `examples/requests.http`
- [x] Pure-stdlib project customizer (`scripts/init_project.py`) and idempotent admin seeder (`scripts/seed_admin.py`)
- [x] Multi-stage non-root `Dockerfile`, pure-backend `docker-compose.yml`, `Makefile`, pre-commit hooks, and GitHub Actions CI (SQLite 3.11/3.12 + PostgreSQL 16 + Docker build)
- [x] Guides, 5 Architecture Decision Records (ADRs), and 3 optional production recipes

---

## Beginner-Friendly Contributions (`good first issue`)

Great first PRs if you are new to FastAPI or open source:

- [ ] **Filter tasks by due date range** (`due_before` / `due_after` query params in `src/app/modules/tasks/`)
- [ ] **Add a `GET /api/v1/tasks/stats` summary endpoint** returning counts grouped by `status` and `priority` for the current user
- [ ] **Add `examples/curl.md` or Postman/Bruno collection** mirroring `examples/requests.http`
- [ ] **Add `pytest` tests for `scripts/init_project.py` edge cases** (existing `.env` without `--force-env`, `--dry-run`, custom `--slug`)
- [ ] **Improve OpenAPI endpoint docstrings & response examples** for common RFC 7807 errors (`401`, `403`, `404`, `409`)
- [ ] **Add a `make clean` target** to remove local caches (`__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `htmlcov`)
- [ ] **Expand docs translations or deployment guides** (e.g. Render, Railway, Fly.io, or VPS with Caddy)

---

## Intermediate Contributions

Great next steps if you are comfortable with async Python, SQLAlchemy, or security:

- [ ] **Email verification flow** (`is_verified` field, verification token, resend endpoint, optional enforcement toggle)
- [ ] **API key authentication module** (hashed API keys with scopes & expiry for machine-to-machine clients)
- [ ] **Soft-delete recipe** (`deleted_at` mixin + guide under `docs/recipes/`)
- [ ] **Audit log module or recipe** capturing sensitive actions (role changes, password resets, admin deletions)
- [ ] **Cursor-based pagination recipe** alongside the default offset pagination in `src/app/core/pagination.py`
- [ ] **Runnable example branches or opt-in extras** for the recipes in `docs/recipes/` (SlowAPI rate limiting, ARQ + Redis, OpenTelemetry)
- [ ] **Load-testing starter** (Locust or k6 script under `examples/` with baseline latency notes)

---

## Non-Goals (Keeping the Core Lean)

To avoid turning into a bloated monolith, the **default branch** intentionally excludes:

- Bundled frontend frameworks (React, Next.js, Vue)
- Hard dependencies on Redis, Celery, Kafka, or reverse proxies like Traefik
- Domain-specific SaaS features (billing, multi-tenancy, notifications)

Those are wonderful topics for **`docs/recipes/`**, community forks, or companion templates!
