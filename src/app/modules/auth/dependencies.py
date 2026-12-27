"""FastAPI authentication and role-based authorization dependencies."""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.session import get_app_settings, get_db
from app.modules.users.models import User, UserRole
from app.modules.users.repository import UserRepository

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/token",
    auto_error=False,
)


async def get_current_user(
    token: Annotated[str | None, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> User:
    """Validate the Bearer access token and load the corresponding user."""
    if not token:
        raise UnauthorizedError(detail="Authentication credentials were not provided.")

    payload = decode_access_token(token, settings)
    subject = payload.get("sub")
    if not isinstance(subject, str):
        raise UnauthorizedError(detail="Invalid access token subject.")

    try:
        user_id = UUID(subject)
    except ValueError as exc:
        raise UnauthorizedError(detail="Invalid access token subject.") from exc

    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise UnauthorizedError(detail="User associated with this token was not found.")
    if not user.is_active:
        raise UnauthorizedError(detail="User account is inactive.")

    return user


async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Ensure the authenticated user account is active."""
    if not current_user.is_active:
        raise UnauthorizedError(detail="User account is inactive.")
    return current_user


def require_roles(
    *roles: UserRole,
) -> Callable[..., Coroutine[Any, Any, User]]:
    """Build a FastAPI dependency that restricts access to specific roles."""
    allowed_roles = frozenset(roles)

    async def _role_checker(
        current_user: Annotated[User, Depends(get_current_active_user)],
    ) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError(detail="You do not have permission to perform this action.")
        return current_user

    return _role_checker


require_admin = require_roles(UserRole.ADMIN)
