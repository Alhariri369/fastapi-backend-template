"""Central model registry imported by Alembic so all tables are discovered.

Import every ORM model module here so `Base.metadata` includes all tables
when Alembic autogenerates or runs migrations.
"""

from app.db.base import Base
from app.modules.auth.models import RefreshToken
from app.modules.tasks.models import Task, TaskPriority, TaskStatus
from app.modules.users.models import User, UserRole

__all__ = [
    "Base",
    "RefreshToken",
    "Task",
    "TaskPriority",
    "TaskStatus",
    "User",
    "UserRole",
]
