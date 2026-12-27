"""Task CRUD API endpoints with pagination, filtering, and ownership checks."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi import status as http_status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import (
    PageParams,
    PaginatedResponse,
    SortOrder,
    get_page_params,
)
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_active_user
from app.modules.tasks.models import TaskPriority, TaskStatus
from app.modules.tasks.repository import TaskSortBy
from app.modules.tasks.schemas import TaskCreate, TaskRead, TaskStatsRead, TaskUpdate
from app.modules.tasks.service import TaskService
from app.modules.users.models import User

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def _get_task_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TaskService:
    return TaskService(session=db)


@router.get(
    "",
    response_model=PaginatedResponse[TaskRead],
    summary="List tasks",
)
async def list_tasks(
    current_user: Annotated[User, Depends(get_current_active_user)],
    page_params: Annotated[PageParams, Depends(get_page_params)],
    service: Annotated[TaskService, Depends(_get_task_service)],
    status: Annotated[
        TaskStatus | None,
        Query(description="Filter tasks by workflow status."),
    ] = None,
    priority: Annotated[
        TaskPriority | None,
        Query(description="Filter tasks by priority level."),
    ] = None,
    search: Annotated[
        str | None,
        Query(description="Case-insensitive search across title and description."),
    ] = None,
    owner_id: Annotated[
        UUID | None,
        Query(description="Filter by owner UUID (honored for administrators only)."),
    ] = None,
    sort_by: Annotated[
        TaskSortBy,
        Query(description="Field used to order results."),
    ] = "created_at",
    sort_order: Annotated[
        SortOrder,
        Query(description="Sort direction: ascending or descending."),
    ] = "desc",
) -> PaginatedResponse[TaskRead]:
    """Return a paginated list of tasks visible to the authenticated user."""
    return await service.list_tasks(
        current_user=current_user,
        page_params=page_params,
        status=status,
        priority=priority,
        search=search,
        owner_id=owner_id,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post(
    "",
    response_model=TaskRead,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a task",
)
async def create_task(
    payload: TaskCreate,
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[TaskService, Depends(_get_task_service)],
) -> TaskRead:
    """Create a new task owned by the current user."""
    created = await service.create_task(current_user, payload)
    return TaskRead.model_validate(created)


@router.get(
    "/stats",
    response_model=TaskStatsRead,
    summary="Count the tasks visible to the caller",
)
async def task_stats(
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[TaskService, Depends(_get_task_service)],
    owner_id: Annotated[
        UUID | None,
        Query(description="Count only this owner's tasks (honored for administrators only)."),
    ] = None,
) -> TaskStatsRead:
    """Return totals per status and priority for the tasks the caller can see."""
    return await service.get_stats(current_user=current_user, owner_id=owner_id)


@router.get(
    "/{task_id}",
    response_model=TaskRead,
    summary="Get a task by ID",
)
async def get_task(
    task_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[TaskService, Depends(_get_task_service)],
) -> TaskRead:
    """Fetch a single task if owned by the caller or requested by an admin."""
    task = await service.get_task_for_user(task_id, current_user)
    return TaskRead.model_validate(task)


@router.patch(
    "/{task_id}",
    response_model=TaskRead,
    summary="Update a task",
)
async def update_task(
    task_id: UUID,
    payload: TaskUpdate,
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[TaskService, Depends(_get_task_service)],
) -> TaskRead:
    """Partially update a task owned by the caller or managed by an admin."""
    updated = await service.update_task(task_id, current_user, payload)
    return TaskRead.model_validate(updated)


@router.delete(
    "/{task_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
    summary="Delete a task",
)
async def delete_task(
    task_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[TaskService, Depends(_get_task_service)],
) -> None:
    """Permanently delete a task owned by the caller or managed by an admin."""
    await service.delete_task(task_id, current_user)
