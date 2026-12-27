"""User profile and admin management API endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, PaginatedResponse, get_page_params
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_active_user, require_admin
from app.modules.auth.schemas import MessageResponse
from app.modules.users.models import User, UserRole
from app.modules.users.schemas import (
    PasswordChangeRequest,
    UserAdminCreate,
    UserAdminUpdate,
    UserRead,
    UserUpdateMe,
)
from app.modules.users.service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


def _get_user_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserService:
    return UserService(session=db)


# NOTE: /me routes must be registered BEFORE /{user_id} so FastAPI matches
# the literal "me" segment instead of trying to parse it as a UUID.


@router.get(
    "/me",
    response_model=UserRead,
    summary="Get current user profile",
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> UserRead:
    """Return the authenticated user's profile."""
    return UserRead.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserRead,
    summary="Update current user profile",
)
async def update_me(
    payload: UserUpdateMe,
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[UserService, Depends(_get_user_service)],
) -> UserRead:
    """Update the authenticated user's email or full name."""
    updated = await service.update_me(current_user, payload)
    return UserRead.model_validate(updated)


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete current user account",
)
async def delete_me(
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[UserService, Depends(_get_user_service)],
) -> None:
    """Permanently delete the authenticated user and cascaded data."""
    await service.delete_me(current_user)


@router.put(
    "/me/password",
    response_model=MessageResponse,
    summary="Change current user password",
)
async def change_my_password(
    payload: PasswordChangeRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[UserService, Depends(_get_user_service)],
) -> MessageResponse:
    """Update the user's password and revoke all active refresh tokens."""
    await service.change_password(current_user, payload)
    return MessageResponse(message="Password updated successfully.")


@router.get(
    "",
    response_model=PaginatedResponse[UserRead],
    summary="List users (admin only)",
)
async def list_users(
    _admin: Annotated[User, Depends(require_admin)],
    page_params: Annotated[PageParams, Depends(get_page_params)],
    service: Annotated[UserService, Depends(_get_user_service)],
    search: Annotated[
        str | None,
        Query(description="Case-insensitive filter on email or full name."),
    ] = None,
    role: Annotated[
        UserRole | None,
        Query(description="Filter users by role."),
    ] = None,
) -> PaginatedResponse[UserRead]:
    """Return a paginated list of user accounts for administrators."""
    return await service.list_users(page_params, search=search, role=role)


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user (admin only)",
)
async def create_user(
    _admin: Annotated[User, Depends(require_admin)],
    payload: UserAdminCreate,
    service: Annotated[UserService, Depends(_get_user_service)],
) -> UserRead:
    """Create a user account with explicit role and active flags."""
    created = await service.create_user_by_admin(payload)
    return UserRead.model_validate(created)


@router.get(
    "/{user_id}",
    response_model=UserRead,
    summary="Get a user by ID (admin only)",
)
async def get_user(
    user_id: UUID,
    _admin: Annotated[User, Depends(require_admin)],
    service: Annotated[UserService, Depends(_get_user_service)],
) -> UserRead:
    """Fetch a single user account by UUID."""
    user = await service.get_user_or_404(user_id)
    return UserRead.model_validate(user)


@router.patch(
    "/{user_id}",
    response_model=UserRead,
    summary="Update a user by ID (admin only)",
)
async def update_user(
    user_id: UUID,
    _admin: Annotated[User, Depends(require_admin)],
    payload: UserAdminUpdate,
    service: Annotated[UserService, Depends(_get_user_service)],
) -> UserRead:
    """Update any field on a user account as an administrator."""
    updated = await service.update_user_by_admin(user_id, payload)
    return UserRead.model_validate(updated)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a user by ID (admin only)",
)
async def delete_user(
    user_id: UUID,
    admin_user: Annotated[User, Depends(require_admin)],
    service: Annotated[UserService, Depends(_get_user_service)],
) -> None:
    """Delete a user account; admins cannot delete themselves here."""
    await service.delete_user_by_admin(user_id, acting_admin_id=admin_user.id)
