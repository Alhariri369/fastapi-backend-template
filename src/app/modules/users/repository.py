"""Data-access layer for user accounts."""

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.users.models import User, UserRole


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcard characters so user searches match literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class UserRepository:
    """Encapsulates all SQLAlchemy queries for the ``users`` table."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: UUID) -> User | None:
        """Fetch a single user by primary key."""
        return await self.session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        """Fetch a single user by normalized (lowercase) email address."""
        stmt = select(User).where(User.email == email.strip().lower())
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_users(
        self,
        *,
        offset: int,
        limit: int,
        search: str | None = None,
        role: UserRole | None = None,
    ) -> tuple[list[User], int]:
        """Return a paginated list of users and the total matching count."""
        filters = []
        if role is not None:
            filters.append(User.role == role)
        if search is not None and search.strip():
            pattern = f"%{_escape_like(search.strip())}%"
            filters.append(
                or_(
                    User.email.ilike(pattern, escape="\\"),
                    User.full_name.ilike(pattern, escape="\\"),
                )
            )

        count_stmt = select(func.count(User.id))
        items_stmt = (
            select(User).order_by(User.created_at.desc(), User.id.asc()).offset(offset).limit(limit)
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
            items_stmt = items_stmt.where(*filters)

        total = int((await self.session.execute(count_stmt)).scalar_one())
        items = list((await self.session.execute(items_stmt)).scalars().all())
        return items, total

    async def create(self, user: User) -> User:
        """Persist a new user row and refresh database-managed defaults."""
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def save(self, user: User) -> User:
        """Flush updates made to an existing user and refresh its state."""
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def delete(self, user: User) -> None:
        """Permanently delete a user record (DB cascades child rows)."""
        await self.session.delete(user)
        await self.session.flush()
