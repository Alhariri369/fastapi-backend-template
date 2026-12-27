# ADR-0001: Async SQLAlchemy 2.0 and Pydantic v2

- **Status**: Accepted
- **Date**: 2026-12-27

## Context

FastAPI is an async-first ASGI framework. Many older Python templates still mix SQLAlchemy 1.x sync sessions (`Query` API) and Pydantic v1 patterns (`orm_mode = True`, `.dict()`). For a modern backend template intended to stay relevant for years, we needed a typed, idiomatic data and validation stack that avoids blocking the event loop on database I/O.

## Decision

We adopt **SQLAlchemy 2.0 in async mode** (`sqlalchemy[asyncio]`, `AsyncSession`, `Mapped[]`, `mapped_column()`, `select()`) paired with **Pydantic v2** (`ConfigDict(from_attributes=True)`, `model_validate`, `model_dump`, `pydantic-settings`).

- `src/app/db/session.py` creates an `AsyncEngine` and an `async_sessionmaker[AsyncSession]` with `expire_on_commit=False` and `autoflush=False`.
- FastAPI routes receive a request-scoped `AsyncSession` via `get_db`.
- Repositories use SQLAlchemy 2.0 typed `select()` statements exclusively.

## Consequences

### Positive
- Non-blocking database I/O matches FastAPI's async execution model.
- Strong static typing with strict Mypy (`Mapped[T]` + `pydantic.mypy`).
- Faster validation/serialization from Pydantic v2's Rust core (`pydantic-core`).
- Clear separation between ORM models (`models.py`) and API contracts (`schemas.py`).

### Negative / Tradeoffs
- Async SQLAlchemy requires explicit loading strategies—accidental lazy-loading raises `MissingGreenlet` errors.
- Setting `expire_on_commit=False` avoids unexpected reloads after `commit()`, so services explicitly `refresh()` rows when server-updated values are needed.
- Beginners coming from Django ORM or sync SQLAlchemy 1.x face a short learning curve (addressed by [Add Your First Module](../guides/add-your-first-module.md)).

## Alternatives Considered

- **Sync SQLAlchemy 2.0**: Simpler for tiny apps, since FastAPI runs sync routes in a threadpool, but wastes threads under I/O-heavy concurrency and forces mixed async/sync codebases.
- **SQLModel**: Reduces boilerplate by merging ORM and Pydantic models, but blurs API contract vs. database schema boundaries in real-world medium-sized services and lags behind pure SQLAlchemy 2.0 / Pydantic v2 features.
