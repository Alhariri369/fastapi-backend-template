"""Business logic and ownership authorization for tasks."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.pagination import PageParams, PaginatedResponse, SortOrder
from app.modules.tasks.models import Task, TaskPriority, TaskStatus
from app.modules.tasks.repository import TaskRepository, TaskSortBy
from app.modules.tasks.schemas import TaskCreate, TaskRead, TaskUpdate
from app.modules.users.models import User, UserRole


class TaskService:
    """Enforces task ownership rules and delegates persistence to ``TaskRepository``."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = TaskRepository(session)

    async def get_task_for_user(self, task_id: UUID, current_user: User) -> Task:
        """Fetch a task by ID and enforce owner-or-admin access."""
        task = await self.repo.get_by_id(task_id)
        if task is None:
            raise NotFoundError(detail="Task not found.")
        if task.owner_id != current_user.id and current_user.role != UserRole.ADMIN:
            raise ForbiddenError(detail="You do not have permission to access this task.")
        return task

    async def list_tasks(
        self,
        *,
        current_user: User,
        page_params: PageParams,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        search: str | None = None,
        due_before: datetime | None = None,
        owner_id: UUID | None = None,
        sort_by: TaskSortBy = "created_at",
        sort_order: SortOrder = "desc",
    ) -> PaginatedResponse[TaskRead]:
        """List tasks scoped to the current user unless requested by an admin."""
        effective_owner_id = owner_id if current_user.role == UserRole.ADMIN else current_user.id
        items, total = await self.repo.list_tasks(
            offset=page_params.offset,
            limit=page_params.page_size,
            owner_id=effective_owner_id,
            status=status,
            priority=priority,
            search=search,
            due_before=due_before,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        return PaginatedResponse.create(
            items=[TaskRead.model_validate(task) for task in items],
            total=total,
            page=page_params.page,
            page_size=page_params.page_size,
        )

    async def create_task(self, current_user: User, data: TaskCreate) -> Task:
        """Create a new task owned by the authenticated user."""
        task = Task(
            title=data.title.strip(),
            description=data.description,
            status=data.status,
            priority=data.priority,
            due_date=data.due_date,
            owner_id=current_user.id,
        )
        created = await self.repo.create(task)
        await self.session.commit()
        await self.session.refresh(created)
        return created

    async def update_task(
        self,
        task_id: UUID,
        current_user: User,
        data: TaskUpdate,
    ) -> Task:
        """Partially update an existing task after checking ownership."""
        task = await self.get_task_for_user(task_id, current_user)
        fields_set = data.model_fields_set

        if "title" in fields_set and data.title is not None:
            task.title = data.title.strip()
        if "description" in fields_set:
            task.description = data.description
        if "status" in fields_set and data.status is not None:
            task.status = data.status
        if "priority" in fields_set and data.priority is not None:
            task.priority = data.priority
        if "due_date" in fields_set:
            task.due_date = data.due_date

        updated = await self.repo.save(task)
        await self.session.commit()
        await self.session.refresh(updated)
        return updated

    async def delete_task(self, task_id: UUID, current_user: User) -> None:
        """Permanently delete a task after checking ownership."""
        task = await self.get_task_for_user(task_id, current_user)
        await self.repo.delete(task)
        await self.session.commit()
