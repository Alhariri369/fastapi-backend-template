"""Pydantic schemas for authentication and password reset flows."""

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """Payload for registering a new user account."""

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """JSON payload for signing in with email and password."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """Access and refresh token pair returned on login or token refresh."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds.")


class RefreshRequest(BaseModel):
    """Payload carrying the current refresh token to rotate."""

    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    """Payload carrying the refresh token to revoke."""

    refresh_token: str = Field(min_length=1)


class ForgotPasswordRequest(BaseModel):
    """Payload requesting a password reset email."""

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Payload completing a password reset using a signed reset token."""

    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)


class MessageResponse(BaseModel):
    """Simple confirmation message response."""

    message: str
