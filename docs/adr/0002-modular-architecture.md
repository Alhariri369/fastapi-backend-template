# ADR-0002: Modular Architecture

- **Status**: Accepted
- **Date**: 2026-12-27

## Context

FastAPI templates typically organize files in one of two ways:
1. **By technical layer** (`app/models/`, `app/schemas/`, `app/services/`, `app/routers/`)
2. **By feature module** (`app/modules/<feature>/`)

Layer-based folders work when an app has two tables, but once a project grows to 5–10 features, adding or modifying one endpoint forces jumping across five distant directories. Conversely, putting SQL queries directly inside route handlers makes testing and maintenance painful.

## Decision

We organize domain features under `src/app/modules/<module>/`, where each feature module contains up to five focused files:

- `models.py` — SQLAlchemy ORM table definitions
- `schemas.py` — Pydantic v2 request/response DTOs
- `repository.py` — Database queries only (zero FastAPI imports)
- `service.py` — Business rules, RBAC/ownership checks, transaction boundaries, and `AppError` exceptions
- `router.py` — Thin HTTP layer (schemas, dependencies, status codes)

Shared cross-cutting utilities live under `src/app/core/` (`config`, `security`, `logging`, `middleware`, `exceptions`, `pagination`, `email`), and database wiring lives under `src/app/db/` (`base`, `session`, `models`). Small modules like `health` only include the files they actually need (`schemas.py`, `router.py`). `auth` adds `dependencies.py` for reusable route auth guards.

## Consequences

### Positive
- Everything related to a feature lives in one folder—deleting or extracting a feature is straightforward.
- Easy onboarding for beginners: once you understand `tasks`, you understand every future module.
- Clear layering keeps `repository.py` and `service.py` reusable from CLI scripts or background workers (like ARQ).
- Low merge-conflict frequency for teams working on separate modules in parallel.

### Negative / Tradeoffs
- Slightly more files up front for very small resources (a simple CRUD resource has 5 short files).
- Requires light discipline not to leak HTTP exceptions into `repository.py` or raw SQL into `router.py`.

## Alternatives Considered

- **Layer-first layout (`models/`, `routers/`, `schemas/`)**: Familiar from older Flask/FastAPI tutorials, but scales poorly past a handful of domains.
- **Full Hexagonal / Clean Architecture with Ports & Adapters**: Valuable for large enterprise systems, but introduces excessive boilerplate and indirection for small-to-medium projects and beginners.
