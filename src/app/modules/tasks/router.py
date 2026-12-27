"""Task CRUD API endpoints with pagination, filtering, and ownership checks."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi import status as http_status
from fastapi.responses import StreamingResponse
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
from app.modules.tasks.schemas import TaskCreate, TaskRead, TaskUpdate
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


# NOTE: /export must be registered before /{task_id} so "export" is not parsed as a UUID.
@router.get(
    "/export",
    summary="Export tasks as CSV",
    responses={
        http_status.HTTP_200_OK: {
            "content": {"text/csv": {}},
            "description": "CSV file containing the tasks visible to the authenticated user.",
        }
    },
)
async def export_tasks(
    current_user: Annotated[User, Depends(get_current_active_user)],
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
) -> StreamingResponse:
    """Download tasks visible to the authenticated user as a CSV file."""
    return StreamingResponse(
        service.export_tasks_csv(
            current_user=current_user,
            status=status,
            priority=priority,
            search=search,
            owner_id=owner_id,
        ),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tasks.csv"'},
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
