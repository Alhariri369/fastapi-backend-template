# FastAPI Backend Template

[![CI](https://github.com/Alhariri369/fastapi-backend-template/actions/workflows/ci.yml/badge.svg)](https://github.com/Alhariri369/fastapi-backend-template/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

**A clean, production-ready pure-backend FastAPI template—no frontend clutter, no heavy infrastructure to delete before you write your first endpoint.**

Built for beginners learning modern Python APIs, side-project builders shipping fast, and small-to-medium teams who want clear modular structure, real security defaults, and dual SQLite / PostgreSQL support out of the box.

---

## Why This Template?

Most FastAPI starters fall into one of two extremes: too bare to trust in production, or bundled with a React frontend, Traefik, and five containers you immediately spend an afternoon deleting.

| Feature | Bare Boilerplates | **fastapi-backend-template** | Full-Stack Templates |
| :--- | :--- | :--- | :--- |
| Scope | Hello world + minimal config | **Pure backend API** (zero frontend clutter) | Backend + React/TS + reverse proxy |
| Time to first endpoint | Fast, but you rebuild auth/DB/tests | **30 seconds locally (SQLite)** or **1 command (Docker + Postgres)** | Slower; Node, Docker & proxy setup required |
| Architecture | Single `main.py` or tangled layers | **Modular (`models` / `schemas` / `repository` / `service` / `router`)** | Often tightly coupled to frontend flows |
| Auth & Security | Missing or basic HS256 demo | **Argon2, rotating refresh tokens + reuse detection, RBAC** | Often tied to custom UI/email flows |
| Error Format | Mixed FastAPI JSON shapes | **Consistent RFC 7807 `application/problem+json` + `request_id`** | Default FastAPI errors |
| Local Dev DB | Often Postgres-only | **SQLite by default, PostgreSQL 16 in Docker & CI** | Usually Docker Postgres only |
| Docs & DX | Swagger UI only | **Swagger UI, ReDoc, Scalar UI, `examples/requests.http`** | Varies |
| Tooling | Minimal | **`uv`, Ruff, strict Mypy, pytest, Alembic, GitHub Actions** | Heavy multi-language toolchain |

---

## Features at a Glance

- **Pure Python 3.11+ (`src/` layout)** managed with [`uv`](https://docs.astral.sh/uv/), `pyproject.toml`, and locked `uv.lock`
- **Async SQLAlchemy 2.0 + Pydantic v2** with portable `Uuid`, UTC-normalized `TZDateTime`, and non-native `Enum` columns
- **Dual Database Support**: Zero-Docker SQLite (`PRAGMA foreign_keys=ON` + Alembic `render_as_batch=True`) for rapid local dev and PostgreSQL 16 for Docker/staging/production
- **Complete Auth Flow**: Argon2 password hashing (`pwdlib[argon2]`), short-lived JWT access tokens (15m default), DB-backed hashed refresh tokens (7d default) with rotation and family reuse detection, password reset tokens tied to password fingerprints, and `user`/`admin` RBAC
- **Console + SMTP Email**: Logs password reset links to the console by default so dev works immediately; switch to SMTP (or optional Mailpit) via env vars
- **Production Hygiene**: RFC 7807 `application/problem+json` errors, pure ASGI `RequestIDMiddleware` and `SecurityHeadersMiddleware`, structured `structlog` logging (console in dev, JSON in staging/prod), non-root multi-stage Docker image, and health checks (`/health/live`, `/health/ready`)
- **Modern API Docs**: Interactive Swagger UI (`/docs`), ReDoc (`/redoc`), [Scalar UI](https://scalar.com/) (`/scalar`), and OpenAPI schema (`/openapi.json`)
- **Ready-to-Customize CLI**: `scripts/init_project.py` renames metadata, updates config, and generates `.env` with a fresh random `SECRET_KEY`

---

## Architecture

Every request travels through a predictable middleware stack and a clean, testable module pipeline:

```mermaid
flowchart LR
    Client["Client (Web / Mobile / CLI)"] --> RequestID["RequestIDMiddleware"]
    RequestID --> SecHeaders["SecurityHeadersMiddleware"]
    SecHeaders --> CORS["CORSMiddleware"]
    CORS --> Router["FastAPI Router (API Layer)"]
    Router --> Service["Service (Business Logic)"]
    Service --> Repo["Repository (Data Access)"]
    Repo --> SA["Async SQLAlchemy 2.0"]
    SA --> DB[("SQLite / PostgreSQL 16")]
```

- **Router**: Parses HTTP requests, validates Pydantic schemas, enforces auth dependencies, and returns responses.
- **Service**: Holds business rules, ownership/RBAC checks, transactions, and raises domain `AppError` exceptions.
- **Repository**: Runs SQLAlchemy queries only—no HTTP concepts, no `FastAPI` imports.
- **Core**: Shared config, security, logging, middleware, RFC 7807 exception handlers, pagination, and email protocol.

See [ADR-0002: Modular Architecture](docs/adr/0002-modular-architecture.md) for the reasoning behind this split.

---

## Quickstart

Pick the track that fits your setup—both give you the exact same API and interactive docs.

### Track A: 30-Second Local Start (No Docker, SQLite)

Prerequisites: **Python 3.11+**, [`uv`](https://docs.astral.sh/uv/getting-started/installation/), and optionally `make`.

```bash
# 1. Clone (or click "Use this template" on GitHub first!)
git clone https://github.com/Alhariri369/fastapi-backend-template.git
cd fastapi-backend-template

# 2. Install dependencies and create .env (defaults to SQLite: ./dev.db)
make setup

# 3. Apply database migrations
make migrate

# 4. Start the development server with auto-reload
make dev
```

<details>
<summary>Don't have <code>make</code> installed?</summary>

Run the exact underlying commands directly:

```bash
uv sync
cp .env.example .env
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```

</details>

Open your browser:
- **Swagger UI**: http://localhost:8000/docs
- **Scalar UI**: http://localhost:8000/scalar
- **ReDoc**: http://localhost:8000/redoc
- **Health Check**: http://localhost:8000/health/ready

### Track B: 1-Command Docker Compose (PostgreSQL 16)

Prerequisites: **Docker** with Docker Compose.

```bash
# 1. Copy environment variables (edit secrets before deploying anywhere public)
cp .env.example .env

# 2. Start PostgreSQL 16 + API with hot reload (runs migrations & admin seed automatically)
make dev-docker
```

Want to preview real password-reset emails in a local inbox? Start the optional **Mailpit** profile:

```bash
make dev-mail
```

`make dev-mail` starts Mailpit (SMTP port `1025`, web inbox at http://localhost:8025) and automatically configures the API container with `EMAIL_BACKEND=smtp`, `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, and `SMTP_USE_TLS=false`.

To stop all containers:

```bash
make docker-down
```

Ready to take your first authenticated API call step-by-step? Continue with the [Quickstart Guide](docs/guides/quickstart.md).

---

## Customizing for Your Project

When starting a new project from this template, run the pure-stdlib initializer script to update project metadata in `pyproject.toml`, `README.md`, `src/app/core/config.py`, `docker-compose.yml`, `.env.example`, and generate `.env` with a strong random `SECRET_KEY`:

```bash
# Interactive mode
make init-project

# Or non-interactive mode (preview first with --dry-run)
uv run python scripts/init_project.py \
  --name "Inventory API" \
  --slug "inventory-api" \
  --description "Backend service for tracking warehouse inventory." \
  --author "Your Name" \
  --email "you@example.com" \
  --non-interactive \
  --dry-run
```

Supported flags: `--name`, `--slug`, `--description`, `--author`, `--email`, `--dry-run`, `--force-env`, `--non-interactive`.

To seed an initial admin user locally, set `FIRST_ADMIN_EMAIL` and `FIRST_ADMIN_PASSWORD` in `.env` and run:

```bash
make seed-admin
```

---

## Project Structure

```text
fastapi-backend-template/
├── .github/
│   ├── ISSUE_TEMPLATE/          # Bug report, feature request, and good-first-issue forms
│   ├── workflows/ci.yml         # Lint, strict Mypy, SQLite + Postgres matrix, Docker build
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── dependabot.yml           # Weekly updates for uv, GitHub Actions, and Docker
├── alembic/
│   ├── versions/                # Database migrations (starting at 0001_initial_schema.py)
│   ├── env.py                   # Async Alembic runner (render_as_batch=True on SQLite)
│   └── script.py.mako
├── docs/
│   ├── adr/                     # Architecture Decision Records (0001–0005)
│   ├── guides/                  # Quickstart & "Add Your First Module" tutorial
│   └── recipes/                 # Opt-in guides: rate limiting, Redis/ARQ, observability
├── examples/
│   └── requests.http            # Ready-to-run HTTP requests (VS Code REST Client / JetBrains)
├── scripts/
│   ├── init_project.py          # Interactive & CLI template customizer
│   ├── prestart.sh              # Wait for DB -> migrate -> seed admin (used in Docker)
│   └── seed_admin.py            # Idempotent initial admin user seeder
├── src/
│   └── app/
│       ├── api/
│       │   └── v1/router.py     # Combines auth, users, and tasks routers under /api/v1
│       ├── core/
│       │   ├── config.py        # Pydantic Settings + production safety validators
│       │   ├── email.py         # EmailService protocol, Console & SMTP backends
│       │   ├── exceptions.py    # AppError hierarchy & RFC 7807 problem+json handlers
│       │   ├── logging.py       # structlog configuration (console in dev, JSON in prod)
│       │   ├── middleware.py    # Pure ASGI RequestID & SecurityHeaders middleware
│       │   ├── pagination.py    # PageParams & generic PaginatedResponse[T]
│       │   └── security.py      # Argon2 hashing, JWT access & reset tokens
│       ├── db/
│       │   ├── base.py          # Naming convention, Base, TZDateTime, UUID & Timestamp mixins
│       │   ├── models.py        # Central SQLAlchemy model registry for Alembic autogenerate
│       │   └── session.py       # Async engine (SQLite FK pragma / Postgres pooling) & get_db
│       ├── modules/
│       │   ├── health/          # schemas.py, router.py
│       │   ├── auth/            # models.py, schemas.py, dependencies.py, repository.py, service.py, router.py
│       │   ├── users/           # models.py, schemas.py, repository.py, service.py, router.py
│       │   └── tasks/           # models.py, schemas.py, repository.py, service.py, router.py
│       └── main.py              # App factory (create_app), lifespan, middleware, docs endpoints
├── tests/                       # Async pytest suite (unit + integration)
├── .dockerignore
├── .env.example                 # Commented defaults (SQLite dev + commented Postgres example)
├── .gitignore
├── .pre-commit-config.yaml      # Hygiene hooks + Ruff lint/format
├── alembic.ini
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── docker-compose.yml           # postgres:16-alpine + api + optional mailpit (--profile mail)
├── Dockerfile                   # Multi-stage python:3.11-slim + uv non-root container
├── LICENSE                      # MIT
├── Makefile
├── pyproject.toml               # Project metadata, dependencies, Ruff, Mypy, pytest config
├── README.md
├── ROADMAP.md
├── SECURITY.md
└── uv.lock
```

---

## Make Commands

Run `make help` at any time to print all available commands.

| Command | Description |
| :--- | :--- |
| `make help` | Show available Make targets |
| `make setup` | Run `uv sync` and create `.env` from `.env.example` if missing |
| `make dev` | Start local Uvicorn server with hot reload on port `8000` |
| `make dev-docker` | Build and start PostgreSQL 16 + API containers with hot reload |
| `make dev-mail` | Start API, PostgreSQL, and Mailpit (`:1025` SMTP / `:8025` UI) with SMTP auto-enabled |
| `make docker-down` | Stop Docker Compose services (including optional `mail` profile) |
| `make test` | Run pytest test suite |
| `make test-cov` | Run pytest with coverage report (requires `>=85%`) |
| `make lint` | Run Ruff linter |
| `make format` | Format code with Ruff (`ruff format .`) |
| `make typecheck` | Run strict Mypy type checks |
| `make check` | Run lint, format check, typecheck, and tests (matches CI) |
| `make migrate` | Apply Alembic migrations (`alembic upgrade head`) |
| `make revision m="msg"` | Autogenerate a new Alembic migration |
| `make downgrade` | Revert the latest Alembic migration by one step |
| `make seed-admin` | Idempotently create the initial admin user from env vars |
| `make init-project` | Run `scripts/init_project.py` to customize the template |

---

## API Endpoints Overview

Interactive documentation is available at `/docs` (Swagger UI), `/redoc` (ReDoc), `/scalar` (Scalar UI), and `/openapi.json`.

You can also run every request directly from your editor with [`examples/requests.http`](examples/requests.http) (VS Code REST Client or JetBrains HTTP Client).

| Area | Method & Path | Auth | Notes |
| :--- | :--- | :--- | :--- |
| **Health** | `GET /health/live` | Public | Liveness probe |
| | `GET /health/ready` | Public | Readiness probe (checks DB with `SELECT 1`) |
| **Auth** | `POST /api/v1/auth/register` | Public | Create a new user account (`201`) |
| | `POST /api/v1/auth/login` | Public | JSON login → access + refresh tokens |
| | `POST /api/v1/auth/token` | Public | OAuth2 form login (powers Swagger **Authorize**) |
| | `POST /api/v1/auth/refresh` | Public | Rotates refresh token; detects family reuse |
| | `POST /api/v1/auth/logout` | Public | Revokes the provided refresh token |
| | `POST /api/v1/auth/logout-all` | User | Revokes all active refresh tokens for current user |
| | `POST /api/v1/auth/forgot-password` | Public | Always returns `202` (never leaks email existence) |
| | `POST /api/v1/auth/reset-password` | Public | Resets password via fingerprint-bound JWT token |
| **Users** | `GET /api/v1/users/me` | User | Read current user profile |
| | `PATCH /api/v1/users/me` | User | Update current user profile |
| | `DELETE /api/v1/users/me` | User | Delete current account (`204`, cascades tasks & tokens) |
| | `PUT /api/v1/users/me/password` | User | Change password & revoke all active refresh tokens |
| | `GET /api/v1/users` | Admin | Paginated list (filter by `search`, `role`) |
| | `POST /api/v1/users` | Admin | Create user (`201`) |
| | `GET /api/v1/users/{user_id}` | Admin | Get user by ID |
| | `PATCH /api/v1/users/{user_id}` | Admin | Update user by ID |
| | `DELETE /api/v1/users/{user_id}` | Admin | Delete user by ID (`204`, prevents self-delete) |
| **Tasks** | `GET /api/v1/tasks` | User | Paginated list (`status`, `priority`, `search`, `owner_id` admin-only, `sort_by`, `sort_order`) |
| | `GET /api/v1/tasks/export` | User | Download visible tasks as CSV (`status`, `priority`, `search`, `owner_id` admin-only) |
| | `POST /api/v1/tasks` | User | Create task (`201`) |
| | `GET /api/v1/tasks/{task_id}` | Owner / Admin | Get single task |
| | `PATCH /api/v1/tasks/{task_id}` | Owner / Admin | Update task |
| | `DELETE /api/v1/tasks/{task_id}` | Owner / Admin | Delete task (`204`) |

All errors follow **RFC 7807 `application/problem+json`** with `type`, `title`, `status`, `detail`, `instance`, and `request_id` (plus an `errors` list on `422` validation errors).

---

## Documentation

### Guides
- [Quickstart Guide](docs/guides/quickstart.md) — From clone to your first authenticated API call, switching to PostgreSQL, and creating migrations
- [Add Your First Module](docs/guides/add-your-first-module.md) — Hands-on tutorial building a complete `notes` module with tests and migrations

### Architecture Decision Records (ADRs)
- [ADR-0001: Async SQLAlchemy 2.0 and Pydantic v2](docs/adr/0001-async-sqlalchemy-and-pydantic-v2.md)
- [ADR-0002: Modular Architecture](docs/adr/0002-modular-architecture.md)
- [ADR-0003: Dual Database Support (PostgreSQL & SQLite)](docs/adr/0003-dual-database-postgres-and-sqlite.md)
- [ADR-0004: JWT Access and Rotating Refresh Tokens](docs/adr/0004-jwt-access-and-rotating-refresh-tokens.md)
- [ADR-0005: RFC 7807 Problem Details](docs/adr/0005-rfc7807-problem-details.md)

### Optional Recipes
Keep the core lean and add these only when your project genuinely needs them:
- [Rate Limiting with SlowAPI](docs/recipes/rate-limiting.md)
- [Redis & Background Jobs with ARQ](docs/recipes/redis-and-background-jobs.md)
- [Observability (Sentry, OpenTelemetry & Prometheus)](docs/recipes/observability-sentry-otel.md)

---

## New to Open Source?

Welcome! If you've never opened a pull request before—or if you're just getting comfortable exploring GitHub repositories—this project is built to be a friendly place to learn and contribute.

1. **Star or fork the repo** to save it for your next backend project and experiment freely on your own copy.
2. **Browse [`good first issue`](https://github.com/Alhariri369/fastapi-backend-template/labels/good%20first%20issue)** labels and the beginner section of [`ROADMAP.md`](ROADMAP.md) for bite-sized improvements (docs, validation edge cases, new query filters, test coverage, and example requests).
3. **Follow the step-by-step PR walkthrough** in [`CONTRIBUTING.md`](CONTRIBUTING.md)—it covers everything from cloning your fork to running `make check` and responding to review feedback.
4. **Build something of your own!** Use this template as the foundation for a portfolio API, hackathon backend, or company microservice. If you notice a rough edge while building, an issue or PR helps everyone who comes after you.

---

## Security & License

- Please review [`SECURITY.md`](SECURITY.md) before reporting vulnerabilities or deploying to production.
- Released under the [MIT License](LICENSE). Copyright © 2026 [Alhariri369](https://github.com/Alhariri369).
