"""Authentication and password recovery API endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.email import EmailService, get_email_service
from app.db.session import get_app_settings, get_db
from app.modules.auth.dependencies import get_current_active_user
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
)
from app.modules.auth.service import AuthService
from app.modules.users.models import User
from app.modules.users.schemas import UserRead

router = APIRouter(prefix="/auth", tags=["Auth"])


def _get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
) -> AuthService:
    return AuthService(session=db, settings=settings, email_service=email_service)


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(
    payload: RegisterRequest,
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> UserRead:
    """Create a standard user account with an Argon2-hashed password."""
    user = await service.register(payload)
    return UserRead.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Sign in with email and password (JSON)",
)
async def login(
    payload: LoginRequest,
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> TokenResponse:
    """Authenticate using a JSON body and return an access/refresh token pair."""
    return await service.login(str(payload.email), payload.password)


@router.post(
    "/token",
    response_model=TokenResponse,
    summary="Sign in via OAuth2 form (Swagger UI Authorize)",
)
async def login_form(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> TokenResponse:
    """OAuth2 password-flow endpoint used by interactive docs Authorize buttons."""
    return await service.login(form_data.username, form_data.password)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate a refresh token",
)
async def refresh(
    payload: RefreshRequest,
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> TokenResponse:
    """Exchange an active refresh token for a new token pair.

    Reusing an already-rotated or revoked refresh token invalidates the entire
    token family and responds with HTTP 401.
    """
    return await service.refresh(payload.refresh_token)


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke a single refresh token",
)
async def logout(
    payload: LogoutRequest,
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> MessageResponse:
    """Revoke the supplied refresh token if it exists."""
    await service.logout(payload.refresh_token)
    return MessageResponse(message="Logged out successfully.")


@router.post(
    "/logout-all",
    response_model=MessageResponse,
    summary="Revoke all sessions for the current user",
)
async def logout_all(
    current_user: Annotated[User, Depends(get_current_active_user)],
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> MessageResponse:
    """Revoke every active refresh token issued to the authenticated user."""
    await service.logout_all(current_user.id)
    return MessageResponse(message="All active sessions have been revoked.")


@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a password reset email",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> MessageResponse:
    """Always return 202 so account existence is never disclosed."""
    await service.forgot_password(str(payload.email))
    return MessageResponse(
        message="If an account with that email exists, a password reset link has been sent."
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    summary="Reset password with a signed reset token",
)
async def reset_password(
    payload: ResetPasswordRequest,
    service: Annotated[AuthService, Depends(_get_auth_service)],
) -> MessageResponse:
    """Validate the reset token, update the password, and revoke active sessions."""
    await service.reset_password(payload.token, payload.new_password)
    return MessageResponse(message="Password has been reset successfully.")
