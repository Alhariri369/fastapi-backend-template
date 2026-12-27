"""Data-access layer for tasks with filtering, search, and allowlisted sorting."""

from collections.abc import AsyncIterator
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.pagination import SortOrder
from app.modules.tasks.models import Task, TaskPriority, TaskStatus

TaskSortBy = Literal[
    "created_at",
    "updated_at",
    "due_date",
    "priority",
    "title",
    "status",
]

TASK_SORT_COLUMNS: dict[TaskSortBy, InstrumentedAttribute[Any]] = {
    "created_at": Task.created_at,
    "updated_at": Task.updated_at,
    "due_date": Task.due_date,
    "priority": Task.priority,
    "title": Task.title,
    "status": Task.status,
}


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcard characters so user searches match literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class TaskRepository:
    """Encapsulates all SQLAlchemy queries for the ``tasks`` table."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, task_id: UUID) -> Task | None:
        """Fetch a single task by primary key."""
        return await self.session.get(Task, task_id)

    @staticmethod
    def _build_filters(
        *,
        owner_id: UUID | None = None,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        search: str | None = None,
    ) -> list[ColumnElement[bool]]:
        """Build the shared WHERE clauses for task list and export queries."""
        filters: list[ColumnElement[bool]] = []
        if owner_id is not None:
            filters.append(Task.owner_id == owner_id)
        if status is not None:
            filters.append(Task.status == status)
        if priority is not None:
            filters.append(Task.priority == priority)
        if search is not None and search.strip():
            pattern = f"%{_escape_like(search.strip())}%"
            filters.append(
                or_(
                    Task.title.ilike(pattern, escape="\\"),
                    Task.description.ilike(pattern, escape="\\"),
                )
            )
        return filters

    async def list_tasks(
        self,
        *,
        offset: int,
        limit: int,
        owner_id: UUID | None = None,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        search: str | None = None,
        sort_by: TaskSortBy = "created_at",
        sort_order: SortOrder = "desc",
    ) -> tuple[list[Task], int]:
        """Return a filtered, sorted page of tasks and total matching row count."""
        filters = self._build_filters(
            owner_id=owner_id,
            status=status,
            priority=priority,
            search=search,
        )

        sort_column = TASK_SORT_COLUMNS[sort_by]
        primary_order = sort_column.asc() if sort_order == "asc" else sort_column.desc()

        count_stmt = select(func.count(Task.id))
        items_stmt = select(Task).order_by(primary_order, Task.id.asc()).offset(offset).limit(limit)
        if filters:
            count_stmt = count_stmt.where(*filters)
            items_stmt = items_stmt.where(*filters)

        total = int((await self.session.execute(count_stmt)).scalar_one())
        items = list((await self.session.execute(items_stmt)).scalars().all())
        return items, total

    async def iter_tasks_for_export(
        self,
        *,
        owner_id: UUID | None = None,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        search: str | None = None,
    ) -> AsyncIterator[Task]:
        """Stream every task matching the filters in deterministic creation order."""
        filters = self._build_filters(
            owner_id=owner_id,
            status=status,
            priority=priority,
            search=search,
        )
        stmt = (
            select(Task)
            .where(*filters)
            .order_by(Task.created_at.asc(), Task.id.asc())
            .execution_options(yield_per=100)
        )
        result = await self.session.stream_scalars(stmt)
        async for task in result:
            yield task

    async def create(self, task: Task) -> Task:
        """Persist a new task and refresh database-managed defaults."""
        self.session.add(task)
        await self.session.flush()
        await self.session.refresh(task)
        return task

    async def save(self, task: Task) -> Task:
        """Flush updates made to an existing task and refresh its state."""
        await self.session.flush()
        await self.session.refresh(task)
        return task

    async def delete(self, task: Task) -> None:
        """Permanently delete a task record."""
        await self.session.delete(task)
        await self.session.flush()
