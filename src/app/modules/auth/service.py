"""Business logic for registration, login, token rotation, and password reset."""

import hmac
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID, uuid4

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.email import EmailService
from app.core.exceptions import BadRequestError, ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    decode_password_reset_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    password_fingerprint,
    verify_password,
)
from app.modules.auth.repository import RefreshTokenRepository
from app.modules.auth.schemas import RegisterRequest, TokenResponse
from app.modules.users.models import User, UserRole
from app.modules.users.repository import UserRepository

logger = structlog.get_logger(__name__)


def _build_password_reset_url(base_url: str, token: str) -> str:
    """Append the reset token as a ``token`` query parameter safely."""
    parsed = urlsplit(base_url)
    query_params = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key != "token"
    ]
    query_params.append(("token", token))
    return urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urlencode(query_params), parsed.fragment)
    )


class AuthService:
    """Coordinates authentication flows across users, refresh tokens, and email."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        email_service: EmailService,
    ) -> None:
        self.session = session
        self.settings = settings
        self.email_service = email_service
        self.user_repo = UserRepository(session)
        self.token_repo = RefreshTokenRepository(session)

    async def register(self, data: RegisterRequest) -> User:
        """Create a new standard user account after verifying email uniqueness."""
        normalized_email = str(data.email).strip().lower()
        existing = await self.user_repo.get_by_email(normalized_email)
        if existing is not None:
            raise ConflictError(detail="An account with this email already exists.")

        user = User(
            email=normalized_email,
            full_name=data.full_name.strip(),
            hashed_password=hash_password(data.password),
            role=UserRole.USER,
            is_active=True,
        )
        try:
            created = await self.user_repo.create(user)
            await self.session.commit()
            await self.session.refresh(created)
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError(detail="An account with this email already exists.") from exc

        logger.info("user_registered", user_id=str(created.id))
        return created

    async def authenticate(self, email: str, password: str) -> User:
        """Verify email/password credentials and ensure the account is active."""
        normalized_email = email.strip().lower()
        user = await self.user_repo.get_by_email(normalized_email)
        if user is None or not verify_password(password, user.hashed_password):
            raise UnauthorizedError(detail="Incorrect email or password.")
        if not user.is_active:
            raise UnauthorizedError(detail="User account is inactive.")
        return user

    async def _issue_token_pair(
        self,
        user: User,
        *,
        family_id: UUID | None = None,
        token_id: UUID | None = None,
    ) -> TokenResponse:
        """Mint a new access token and persist a hashed refresh token."""
        access_token, expires_in = create_access_token(
            subject=str(user.id),
            role=user.role.value,
            settings=self.settings,
        )
        raw_refresh_token = generate_refresh_token()
        expires_at = datetime.now(UTC) + timedelta(days=self.settings.REFRESH_TOKEN_EXPIRE_DAYS)
        await self.token_repo.create(
            user_id=user.id,
            family_id=family_id if family_id is not None else uuid4(),
            token_hash=hash_token(raw_refresh_token),
            expires_at=expires_at,
            token_id=token_id,
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh_token,
            token_type="bearer",
            expires_in=expires_in,
        )

    async def login(self, email: str, password: str) -> TokenResponse:
        """Authenticate a user and start a fresh refresh token rotation family."""
        user = await self.authenticate(email, password)
        tokens = await self._issue_token_pair(user)
        await self.session.commit()
        logger.info("user_logged_in", user_id=str(user.id))
        return tokens

    async def refresh(self, raw_refresh_token: str) -> TokenResponse:
        """Rotate a refresh token and revoke the entire family on reuse."""
        now = datetime.now(UTC)
        token_record = await self.token_repo.get_by_token_hash(hash_token(raw_refresh_token))
        if token_record is None:
            raise UnauthorizedError(detail="Invalid refresh token.")

        if token_record.revoked_at is not None or token_record.replaced_by_id is not None:
            await self.token_repo.revoke_family(token_record.family_id, revoked_at=now)
            # Commit immediately so reuse revocation persists after raising HTTP 401.
            await self.session.commit()
            logger.warning(
                "refresh_token_reuse_detected",
                user_id=str(token_record.user_id),
                family_id=str(token_record.family_id),
            )
            raise UnauthorizedError(detail="Refresh token reuse detected. Please log in again.")

        if token_record.expires_at <= now:
            token_record.revoked_at = now
            await self.session.commit()
            raise UnauthorizedError(detail="Refresh token has expired.")

        user = await self.user_repo.get_by_id(token_record.user_id)
        if user is None or not user.is_active:
            await self.token_repo.revoke_family(token_record.family_id, revoked_at=now)
            await self.session.commit()
            raise UnauthorizedError(detail="User account is unavailable or inactive.")

        new_token_id = uuid4()
        tokens = await self._issue_token_pair(
            user,
            family_id=token_record.family_id,
            token_id=new_token_id,
        )
        token_record.revoked_at = now
        token_record.replaced_by_id = new_token_id
        await self.session.commit()
        return tokens

    async def logout(self, raw_refresh_token: str) -> None:
        """Revoke the provided refresh token if it exists and is still active."""
        token_record = await self.token_repo.get_by_token_hash(hash_token(raw_refresh_token))
        if token_record is not None and token_record.revoked_at is None:
            token_record.revoked_at = datetime.now(UTC)
            await self.session.commit()

    async def logout_all(self, user_id: UUID) -> int:
        """Revoke all active refresh tokens belonging to the given user."""
        revoked = await self.token_repo.revoke_all_for_user(user_id, revoked_at=datetime.now(UTC))
        await self.session.commit()
        logger.info("user_logged_out_all", user_id=str(user_id), revoked_count=revoked)
        return revoked

    async def forgot_password(self, email: str) -> None:
        """Send a password reset email when the account exists without leaking status."""
        normalized_email = email.strip().lower()
        user = await self.user_repo.get_by_email(normalized_email)
        if user is None or not user.is_active:
            return

        fingerprint = password_fingerprint(user.hashed_password)
        reset_token = create_password_reset_token(
            subject=str(user.id),
            pwd_fingerprint=fingerprint,
            settings=self.settings,
        )
        reset_url = _build_password_reset_url(self.settings.PASSWORD_RESET_URL_BASE, reset_token)
        await self.email_service.send_password_reset_email(
            to_email=user.email,
            full_name=user.full_name,
            reset_url=reset_url,
            token=reset_token,
        )
        logger.info("password_reset_requested", user_id=str(user.id))

    async def reset_password(self, token: str, new_password: str) -> None:
        """Validate a password reset token, update the password, and revoke sessions."""
        subject, token_fp = decode_password_reset_token(token, self.settings)
        try:
            user_id = UUID(subject)
        except ValueError as exc:
            raise BadRequestError(detail="Invalid or expired password reset token.") from exc

        user = await self.user_repo.get_by_id(user_id)
        if user is None or not user.is_active:
            raise BadRequestError(detail="Invalid or expired password reset token.")

        current_fp = password_fingerprint(user.hashed_password)
        if not hmac.compare_digest(current_fp, token_fp):
            raise BadRequestError(detail="Invalid or expired password reset token.")

        user.hashed_password = hash_password(new_password)
        await self.token_repo.revoke_all_for_user(user.id, revoked_at=datetime.now(UTC))
        await self.session.commit()
        logger.info("password_reset_completed", user_id=str(user.id))
