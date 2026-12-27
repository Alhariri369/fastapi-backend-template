"""Password hashing (Argon2) and JWT/token helpers."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings
from app.core.exceptions import BadRequestError, UnauthorizedError

_password_hash = PasswordHash((Argon2Hasher(),))


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return _password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    try:
        return _password_hash.verify(plain_password, hashed_password)
    except (UnknownHashError, ValueError, TypeError):
        return False


def password_fingerprint(hashed_password: str) -> str:
    """Return a short SHA-256 fingerprint of a password hash to bind reset tokens."""
    return hashlib.sha256(hashed_password.encode("utf-8")).hexdigest()[:16]


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of an opaque token for safe database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> str:
    """Generate a cryptographically secure URL-safe opaque refresh token."""
    return secrets.token_urlsafe(48)


def create_access_token(subject: str, role: str, settings: Settings) -> tuple[str, int]:
    """Create a signed JWT access token and return `(token, expires_in_seconds)`."""
    expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "jti": uuid4().hex,
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    token = jwt.encode(
        payload,
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    return token, expires_in


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a JWT access token, returning its claims."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY.get_secret_value(),
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid or expired access token.") from exc

    if payload.get("type") != "access":
        raise UnauthorizedError("Invalid token type.")

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        raise UnauthorizedError("Invalid token subject.")

    return payload


def create_password_reset_token(
    subject: str,
    pwd_fingerprint: str,
    settings: Settings,
) -> str:
    """Create a short-lived signed JWT reset token tied to the current password hash."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "fp": pwd_fingerprint,
        "type": "password_reset",
        "jti": uuid4().hex,
        "iat": now,
        "exp": now + timedelta(minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(
        payload,
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_password_reset_token(token: str, settings: Settings) -> tuple[str, str]:
    """Decode a password reset token and return `(subject, password_fingerprint)`."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY.get_secret_value(),
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "fp", "exp", "iat", "type"]},
        )
    except jwt.InvalidTokenError as exc:
        raise BadRequestError("Invalid or expired password reset token.") from exc

    if payload.get("type") != "password_reset":
        raise BadRequestError("Invalid password reset token type.")

    subject = payload.get("sub")
    fingerprint = payload.get("fp")
    if not isinstance(subject, str) or not subject:
        raise BadRequestError("Invalid password reset token subject.")
    if not isinstance(fingerprint, str) or not fingerprint:
        raise BadRequestError("Invalid password reset token fingerprint.")

    return subject, fingerprint
