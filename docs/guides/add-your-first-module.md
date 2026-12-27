# Add Your First Module

This hands-on tutorial walks through adding a brand-new **`notes`** module following the exact layered pattern used by `tasks` and `users`:

```text
src/app/modules/notes/
├── __init__.py
├── models.py       # SQLAlchemy ORM table definition
├── schemas.py      # Pydantic v2 request & response models
├── repository.py   # Pure database queries (no FastAPI imports)
├── service.py      # Business logic, ownership checks, AppError exceptions
└── router.py       # Thin HTTP endpoints, dependencies, status codes
```

By the end, you'll have a fully authenticated, paginated CRUD API at `/api/v1/notes`, a portable Alembic migration (SQLite + PostgreSQL), and an integration test passing `make check`.

---

## Step 1: Create the Module Package

```bash
mkdir -p src/app/modules/notes
touch src/app/modules/notes/__init__.py
```

---

## Step 2: Define the ORM Model (`models.py`)

Use `UUIDPrimaryKeyMixin`, `TimestampMixin`, and `Base` from `app.db.base` so primary keys and UTC timestamps work identically on SQLite and PostgreSQL.

Create `src/app/modules/notes/models.py`:

```python
"""SQLAlchemy model for user notes."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Note(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A short note owned by a single user."""

    __tablename__ = "notes"

    title: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    owner_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
```

> **Adding an enum column?** Always use `Enum(MyStrEnum, native_enum=False, length=32)` so Alembic migrations work identically on SQLite and PostgreSQL without `CREATE TYPE` headaches.

---

## Step 3: Define Pydantic Schemas (`schemas.py`)

Create `src/app/modules/notes/schemas.py`:

```python
"""Pydantic schemas for notes endpoints."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NoteCreate(BaseModel):
    """Payload to create a new note."""

    title: str = Field(min_length=1, max_length=160)
    content: str = Field(default="", max_length=10_000)


class NoteUpdate(BaseModel):
    """Partial update payload for an existing note."""

    title: str | None = Field(default=None, min_length=1, max_length=160)
    content: str | None = Field(default=None, max_length=10_000)


class NoteRead(BaseModel):
    """Public representation of a note returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    content: str
    owner_id: UUID
    created_at: datetime
    updated_at: datetime
```

---

## Step 4: Write the Repository (`repository.py`)

Keep `repository.py` focused strictly on SQLAlchemy queries—no `FastAPI`, no HTTP status codes, no `AppError` exceptions.

Create `src/app/modules/notes/repository.py`:

```python
"""Database access layer for notes."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notes.models import Note


class NoteRepository:
    """Async repository encapsulating Note queries."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_by_id(self, note_id: UUID) -> Note | None:
        """Fetch a note by primary key, or None if missing."""
        result = await self._db.execute(select(Note).where(Note.id == note_id))
        return result.scalar_one_or_none()

    async def list_for_owner(
        self,
        owner_id: UUID,
        *,
        offset: int,
        limit: int,
    ) -> tuple[list[Note], int]:
        """Return a page of notes owned by ``owner_id`` and the total count."""
        count_stmt = select(func.count()).select_from(Note).where(Note.owner_id == owner_id)
        total = int((await self._db.execute(count_stmt)).scalar_one())

        stmt = (
            select(Note)
            .where(Note.owner_id == owner_id)
            .order_by(Note.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        items = list((await self._db.execute(stmt)).scalars().all())
        return items, total

    async def create(self, note: Note) -> Note:
        """Persist a new note and refresh server/default fields."""
        self._db.add(note)
        await self._db.flush()
        await self._db.refresh(note)
        return note

    async def delete(self, note: Note) -> None:
        """Remove a note from the current session."""
        await self._db.delete(note)
        await self._db.flush()
```

---

## Step 5: Write the Service (`service.py`)

`service.py` enforces ownership, coordinates transactions, and raises domain exceptions (`NotFoundError`, `ForbiddenError`) that automatically serialize as RFC 7807 `application/problem+json`.

Create `src/app/modules/notes/service.py`:

```python
"""Business logic for notes."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.pagination import PageParams, PaginatedResponse
from app.modules.notes.models import Note
from app.modules.notes.repository import NoteRepository
from app.modules.notes.schemas import NoteCreate, NoteRead, NoteUpdate
from app.modules.users.models import User, UserRole


class NoteService:
    """Use-case orchestration for note CRUD operations."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._repo = NoteRepository(db)

    def _ensure_access(self, note: Note, current_user: User) -> None:
        if note.owner_id != current_user.id and current_user.role != UserRole.ADMIN:
            raise ForbiddenError("You do not have permission to access this note.")

    async def list_notes(
        self,
        *,
        current_user: User,
        page_params: PageParams,
    ) -> PaginatedResponse[NoteRead]:
        """Return paginated notes owned by the current user."""
        items, total = await self._repo.list_for_owner(
            current_user.id,
            offset=page_params.offset,
            limit=page_params.page_size,
        )
        return PaginatedResponse.create(
            items=[NoteRead.model_validate(item) for item in items],
            total=total,
            page=page_params.page,
            page_size=page_params.page_size,
        )

    async def create_note(self, *, current_user: User, payload: NoteCreate) -> Note:
        """Create a note owned by the current user."""
        note = Note(
            title=payload.title,
            content=payload.content,
            owner_id=current_user.id,
        )
        created = await self._repo.create(note)
        await self._db.commit()
        return created

    async def get_note(self, *, note_id: UUID, current_user: User) -> Note:
        """Fetch a single note after verifying access."""
        note = await self._repo.get_by_id(note_id)
        if note is None:
            raise NotFoundError(f"Note {note_id} not found.")
        self._ensure_access(note, current_user)
        return note

    async def update_note(
        self,
        *,
        note_id: UUID,
        current_user: User,
        payload: NoteUpdate,
    ) -> Note:
        """Partially update an existing note."""
        note = await self.get_note(note_id=note_id, current_user=current_user)
        for field, value in payload.model_dump(exclude_unset=True).items():
            setattr(note, field, value)
        await self._db.commit()
        await self._db.refresh(note)
        return note

    async def delete_note(self, *, note_id: UUID, current_user: User) -> None:
        """Delete a note owned by the current user (or any note for admins)."""
        note = await self.get_note(note_id=note_id, current_user=current_user)
        await self._repo.delete(note)
        await self._db.commit()
```

---

## Step 6: Wire the Router (`router.py`)

Create `src/app/modules/notes/router.py`:

```python
"""HTTP routes for the notes module."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, PaginatedResponse, get_page_params
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_active_user
from app.modules.notes.schemas import NoteCreate, NoteRead, NoteUpdate
from app.modules.notes.service import NoteService
from app.modules.users.models import User

router = APIRouter(prefix="/notes", tags=["notes"])

DBSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_active_user)]
Pagination = Annotated[PageParams, Depends(get_page_params)]


@router.get("", response_model=PaginatedResponse[NoteRead])
async def list_notes(
    db: DBSession,
    current_user: CurrentUser,
    page_params: Pagination,
) -> PaginatedResponse[NoteRead]:
    """List the current user's notes with pagination."""
    return await NoteService(db).list_notes(
        current_user=current_user,
        page_params=page_params,
    )


@router.post("", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: NoteCreate,
    db: DBSession,
    current_user: CurrentUser,
) -> NoteRead:
    """Create a new note."""
    note = await NoteService(db).create_note(current_user=current_user, payload=payload)
    return NoteRead.model_validate(note)


@router.get("/{note_id}", response_model=NoteRead)
async def get_note(
    note_id: UUID,
    db: DBSession,
    current_user: CurrentUser,
) -> NoteRead:
    """Get a single note by ID."""
    note = await NoteService(db).get_note(note_id=note_id, current_user=current_user)
    return NoteRead.model_validate(note)


@router.patch("/{note_id}", response_model=NoteRead)
async def update_note(
    note_id: UUID,
    payload: NoteUpdate,
    db: DBSession,
    current_user: CurrentUser,
) -> NoteRead:
    """Partially update a note."""
    note = await NoteService(db).update_note(
        note_id=note_id,
        current_user=current_user,
        payload=payload,
    )
    return NoteRead.model_validate(note)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: UUID,
    db: DBSession,
    current_user: CurrentUser,
) -> Response:
    """Delete a note."""
    await NoteService(db).delete_note(note_id=note_id, current_user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
```

---

## Step 7: Register the Model & Router

1. **Import `Note` in `src/app/db/models.py`** so Alembic autogenerate detects the new table:

```python
from app.modules.notes.models import Note  # noqa: F401
```

2. **Mount `notes_router` in `src/app/api/v1/router.py`**:

```python
from app.modules.notes.router import router as notes_router

api_v1_router.include_router(notes_router)
```

---

## Step 8: Generate & Apply the Alembic Migration

```bash
make revision m="add notes table"
```

Open the generated file in `alembic/versions/` and double-check that both `upgrade()` and `downgrade()` look right (creating and dropping `notes` and its `owner_id` index). Then apply it:

```bash
make migrate
```

---

## Step 9: Add an Integration Test

Create `tests/test_notes.py` (reusing the `client` and auth fixtures from `tests/conftest.py`):

```python
"""Integration tests for the notes module."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_notes_crud_flow(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
) -> None:
    # Create
    create_resp = await client.post(
        "/api/v1/notes",
        json={"title": "Hello", "content": "First note"},
        headers=user_auth_headers,
    )
    assert create_resp.status_code == 201
    note_id = create_resp.json()["id"]

    # List
    list_resp = await client.get("/api/v1/notes", headers=user_auth_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Update
    patch_resp = await client.patch(
        f"/api/v1/notes/{note_id}",
        json={"title": "Updated"},
        headers=user_auth_headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["title"] == "Updated"

    # Delete
    delete_resp = await client.delete(
        f"/api/v1/notes/{note_id}",
        headers=user_auth_headers,
    )
    assert delete_resp.status_code == 204
```

*(Check the exact fixture names in `tests/conftest.py`—for instance, if your auth helper registers and logs in via a fixture or helper function, reuse it directly.)*

---

## Step 10: Run Quality Checks

```bash
make check
```

If everything passes Ruff, strict Mypy, and pytest, start `make dev` and try your new endpoints at **http://localhost:8000/docs** and **http://localhost:8000/scalar**!

---

## What to Try Next

- Add a `search` query parameter to `GET /api/v1/notes` filtering `title` and `content` case-insensitively.
- Add an optional `note_tag` or `is_pinned` boolean column and generate a second migration.
- Check how `src/app/modules/tasks/` implements `sort_by` and `sort_order` validation with a `Literal` whitelist.
