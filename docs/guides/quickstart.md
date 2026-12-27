# Quickstart Guide

This walkthrough takes you from a fresh clone to your first authenticated API call, exploring Scalar UI, switching from SQLite to PostgreSQL 16, and creating your first Alembic migration.

> Prefer the ultra-short version? See the [README](../../README.md#quickstart).

---

## 1. Prerequisites

- **Python 3.11+**
- **[`uv`](https://docs.astral.sh/uv/getting-started/installation/)** for fast, reproducible dependency management
- Optional: `make` (pre-installed on Linux/macOS; on Windows you can run the `uv run ...` commands directly)
- Optional: **Docker** if you want to run PostgreSQL 16 or Mailpit locally

---

## 2. Clone, Install, and Start (SQLite)

```bash
git clone https://github.com/Alhariri369/fastapi-backend-template.git
cd fastapi-backend-template

# Installs dependencies via uv and copies .env.example -> .env
make setup

# Runs Alembic migrations against sqlite+aiosqlite:///./dev.db
make migrate

# Starts Uvicorn with hot reload on http://localhost:8000
make dev
```

Verify the server is healthy:

```bash
curl http://localhost:8000/health/live
# {"status":"ok"}

curl http://localhost:8000/health/ready
# {"status":"ready","database":"ok"}
```

---

## 3. Register Your First User

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "alex@example.com",
    "full_name": "Alex Builder",
    "password": "strong-password-123"
  }'
```

You'll get a `201 Created` JSON response containing the new user's `id`, `email`, `full_name`, `role` (`"user"`), `is_active` (`true`), `created_at`, and `updated_at`.

---

## 4. Log In (JSON Endpoint)

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "alex@example.com",
    "password": "strong-password-123"
  }'
```

Response:

```json
{
  "access_token": "eyJhbG...",
  "refresh_token": "dGhpcy1pcy...",
  "token_type": "bearer",
  "expires_in": 900
}
```

Save `access_token` in your shell to reuse in the next step:

```bash
export TOKEN="<paste-access-token-here>"
```

> Tip: If you use VS Code (REST Client) or JetBrains IDEs, open [`examples/requests.http`](../../examples/requests.http) to execute all endpoints with a single click—tokens are captured automatically!

---

## 5. Authenticate in Swagger UI

1. Open **http://localhost:8000/docs**.
2. Click the green **Authorize** button at the top right.
3. Enter your **username** (your email: `alex@example.com`) and **password** (`strong-password-123`).
4. Leave `client_id` and `client_secret` blank, then click **Authorize**.

Behind the scenes, Swagger UI posts form data to `POST /api/v1/auth/token`, retrieves your JWT access token, and automatically attaches `Authorization: Bearer <token>` to every "Try it out" request.

---

## 6. Create and Filter Tasks

Create a task:

```bash
curl -X POST http://localhost:8000/api/v1/tasks \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Ship first FastAPI feature",
    "description": "Add a custom module following the guide",
    "priority": "high",
    "status": "todo"
  }'
```

List your tasks with filtering, search, sorting, and pagination:

```bash
curl "http://localhost:8000/api/v1/tasks?status=todo&priority=high&search=FastAPI&sort_by=created_at&sort_order=desc&page=1&page_size=20" \
  -H "Authorization: Bearer $TOKEN"
```

You'll receive a `PaginatedResponse` with `items`, `total`, `page`, `page_size`, `pages`, `has_next`, and `has_prev`.

Notice how errors look if you request a missing task ID or skip your token—every error returns **RFC 7807 `application/problem+json`** with a traceable `request_id`:

```json
{
  "type": "urn:problem:unauthorized",
  "title": "Unauthorized",
  "status": 401,
  "detail": "Not authenticated",
  "instance": "/api/v1/tasks",
  "request_id": "9a1f..."
}
```

---

## 7. Explore Scalar UI & ReDoc

In addition to Swagger UI (`/docs`), the API exposes:
- **Scalar UI**: **http://localhost:8000/scalar** — a crisp, modern interactive API client and reference.
- **ReDoc**: **http://localhost:8000/redoc** — clean, printable documentation.
- **OpenAPI Schema**: **http://localhost:8000/openapi.json** — feed directly into client generators or Postman/Bruno.

To turn docs off in a locked-down production deployment, set `DOCS_ENABLED=false` in your environment.

---

## 8. Test Password Reset Locally

By default `EMAIL_BACKEND=console`, so calling `POST /api/v1/auth/forgot-password` logs the password reset link and token directly in your Uvicorn terminal—no SMTP account needed!

Want a real local web inbox instead? Run `make dev-mail` (Docker Compose with the `mail` profile) and open **http://localhost:8025**—it automatically passes `EMAIL_BACKEND=smtp`, `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, and `SMTP_USE_TLS=false` to the API container. (If running Compose manually without `make dev-mail`, set those four variables in your shell or environment.)

---

## 9. Switching from SQLite to PostgreSQL 16

Because models use portable SQLAlchemy types (`Uuid`, `TZDateTime`, non-native `Enum`), switching to PostgreSQL takes zero code changes:

### Option A: Docker Compose (fastest)

```bash
# Stop your local SQLite server if running, then:
make dev-docker
```

`docker-compose.yml` starts `postgres:16-alpine`, overrides `DATABASE_URL` to `postgresql+asyncpg://postgres:postgres@postgres:5432/app`, runs `scripts/prestart.sh` (waits for DB → runs `alembic upgrade head` → runs `scripts/seed_admin.py`), and starts Uvicorn with hot reload on port `8000`.

### Option B: Existing Local or Managed PostgreSQL

Update `.env`:

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/fastapi_db
```

Then run:

```bash
make migrate
make seed-admin   # optional, if FIRST_ADMIN_EMAIL / FIRST_ADMIN_PASSWORD are set
make dev
```

---

## 10. Creating an Alembic Migration

Whenever you add or modify a SQLAlchemy model (and make sure it is imported in `src/app/db/models.py`):

```bash
# 1. Autogenerate a migration script under alembic/versions/
make revision m="add priority index"

# 2. Always inspect the generated file! Verify columns, indexes, and downgrade()

# 3. Apply it
make migrate

# Optional: verify downgrade works cleanly, then re-upgrade
make downgrade
make migrate
```

On SQLite, `alembic/env.py` automatically enables `render_as_batch=True` so column alterations succeed without manual SQL rewrites.

---

## Next Steps

- Build your own resource in [Add Your First Module](add-your-first-module.md).
- Read how key design choices were made in [`docs/adr/`](../adr/0002-modular-architecture.md).
- Ready to share your code or open a PR? Check [`CONTRIBUTING.md`](../../CONTRIBUTING.md).
