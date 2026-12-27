"""Business logic for user profile management and administration."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.pagination import PageParams, PaginatedResponse
from app.core.security import hash_password, verify_password
from app.modules.auth.repository import RefreshTokenRepository
from app.modules.users.models import User, UserRole
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import (
    PasswordChangeRequest,
    UserAdminCreate,
    UserAdminUpdate,
    UserRead,
    UserUpdateMe,
)


class UserService:
    """Coordinates profile updates, password changes, and admin user operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.user_repo = UserRepository(session)
        self.token_repo = RefreshTokenRepository(session)

    async def get_user_or_404(self, user_id: UUID) -> User:
        """Load a user by ID or raise HTTP 404."""
        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            raise NotFoundError(detail="User not found.")
        return user

    async def update_me(self, current_user: User, data: UserUpdateMe) -> User:
        """Update allowed profile fields on the authenticated user's account."""
        if data.email is not None:
            normalized_email = str(data.email).strip().lower()
            if normalized_email != current_user.email:
                existing = await self.user_repo.get_by_email(normalized_email)
                if existing is not None and existing.id != current_user.id:
                    raise ConflictError(detail="An account with this email already exists.")
                current_user.email = normalized_email

        if data.full_name is not None:
            current_user.full_name = data.full_name.strip()

        try:
            updated = await self.user_repo.save(current_user)
            await self.session.commit()
            await self.session.refresh(updated)
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError(detail="An account with this email already exists.") from exc
        return updated

    async def delete_me(self, current_user: User) -> None:
        """Permanently delete the authenticated user and cascaded child records."""
        await self.user_repo.delete(current_user)
        await self.session.commit()

    async def change_password(
        self,
        current_user: User,
        data: PasswordChangeRequest,
    ) -> None:
        """Verify the current password, store a new hash, and revoke active sessions."""
        if not verify_password(data.current_password, current_user.hashed_password):
            raise BadRequestError(detail="Current password is incorrect.")

        current_user.hashed_password = hash_password(data.new_password)
        await self.token_repo.revoke_all_for_user(current_user.id, revoked_at=datetime.now(UTC))
        await self.session.commit()

    async def list_users(
        self,
        page_params: PageParams,
        *,
        search: str | None = None,
        role: UserRole | None = None,
    ) -> PaginatedResponse[UserRead]:
        """Return a paginated, optionally filtered list of users."""
        items, total = await self.user_repo.list_users(
            offset=page_params.offset,
            limit=page_params.page_size,
            search=search,
            role=role,
        )
        return PaginatedResponse.create(
            items=[UserRead.model_validate(user) for user in items],
            total=total,
            page=page_params.page,
            page_size=page_params.page_size,
        )

    async def create_user_by_admin(self, data: UserAdminCreate) -> User:
        """Create a user account with explicit role and active status."""
        normalized_email = str(data.email).strip().lower()
        existing = await self.user_repo.get_by_email(normalized_email)
        if existing is not None:
            raise ConflictError(detail="An account with this email already exists.")

        user = User(
            email=normalized_email,
            full_name=data.full_name.strip(),
            hashed_password=hash_password(data.password),
            role=data.role,
            is_active=data.is_active,
        )
        try:
            created = await self.user_repo.create(user)
            await self.session.commit()
            await self.session.refresh(created)
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError(detail="An account with this email already exists.") from exc
        return created

    async def update_user_by_admin(
        self,
        user_id: UUID,
        data: UserAdminUpdate,
    ) -> User:
        """Update any user field as an administrator."""
        user = await self.get_user_or_404(user_id)
        revoke_sessions = False

        if data.email is not None:
            normalized_email = str(data.email).strip().lower()
            if normalized_email != user.email:
                existing = await self.user_repo.get_by_email(normalized_email)
                if existing is not None and existing.id != user.id:
                    raise ConflictError(detail="An account with this email already exists.")
                user.email = normalized_email

        if data.full_name is not None:
            user.full_name = data.full_name.strip()

        if data.password is not None:
            user.hashed_password = hash_password(data.password)
            revoke_sessions = True

        if data.role is not None:
            user.role = data.role

        if data.is_active is not None:
            user.is_active = data.is_active
            if not data.is_active:
                revoke_sessions = True

        if revoke_sessions:
            await self.token_repo.revoke_all_for_user(user.id, revoked_at=datetime.now(UTC))

        try:
            updated = await self.user_repo.save(user)
            await self.session.commit()
            await self.session.refresh(updated)
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError(detail="An account with this email already exists.") from exc
        return updated

    async def delete_user_by_admin(
        self,
        target_user_id: UUID,
        *,
        acting_admin_id: UUID,
    ) -> None:
        """Delete a user account while preventing admins from deleting themselves."""
        if target_user_id == acting_admin_id:
            raise BadRequestError(
                detail="Administrators cannot delete their own account via this endpoint."
            )
        user = await self.get_user_or_404(target_user_id)
        await self.user_repo.delete(user)
        await self.session.commit()
