"""Pydantic schemas for user profiles and administration."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.users.models import UserRole


class UserRead(BaseModel):
    """Public representation of a user account (never exposes password hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UserUpdateMe(BaseModel):
    """Fields a signed-in user may update on their own profile."""

    email: EmailStr | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=255)


class PasswordChangeRequest(BaseModel):
    """Request payload for changing the current user's password."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserAdminCreate(BaseModel):
    """Payload used by administrators to create a new user account."""

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.USER
    is_active: bool = True


class UserAdminUpdate(BaseModel):
    """Payload used by administrators to update any user account."""

    email: EmailStr | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: UserRole | None = None
    is_active: bool | None = None
