"""Unit tests for Argon2 password hashing, opaque tokens, and JWT helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.exceptions import BadRequestError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    decode_access_token,
    decode_password_reset_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    password_fingerprint,
    verify_password,
)


def _make_settings(secret: str = "unit-test-secret-key-at-least-32-characters-long") -> Settings:
    return Settings(ENVIRONMENT="test", SECRET_KEY=SecretStr(secret))


def test_argon2_hash_and_verify() -> None:
    """Hashed passwords verify positively and reject wrong or malformed hashes."""
    hashed = hash_password("CorrectHorseBatteryStaple!")
    assert hashed != "CorrectHorseBatteryStaple!"
    assert hashed.startswith("$argon2")
    assert verify_password("CorrectHorseBatteryStaple!", hashed) is True
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("anything", "not-a-valid-hash") is False


def test_password_fingerprint_stability_and_sensitivity() -> None:
    """Password fingerprints are deterministic and change whenever the hash changes."""
    hash_a = hash_password("PasswordOne123!")
    hash_b = hash_password("PasswordOne123!")

    fp_a1 = password_fingerprint(hash_a)
    fp_a2 = password_fingerprint(hash_a)
    fp_b = password_fingerprint(hash_b)

    assert len(fp_a1) == 16
    assert fp_a1 == fp_a2
    assert fp_a1 != fp_b


def test_token_hashing_and_refresh_token_uniqueness() -> None:
    """Token hashes are deterministic SHA-256 digests and refresh tokens are unique."""
    assert hash_token("opaque-token") == hash_token("opaque-token")
    assert len(hash_token("opaque-token")) == 64
    assert hash_token("token-a") != hash_token("token-b")

    generated = {generate_refresh_token() for _ in range(25)}
    assert len(generated) == 25
    assert all(len(token) >= 40 for token in generated)


def test_access_token_round_trip() -> None:
    """Created access tokens decode with expected subject, role, and expiry claims."""
    settings = _make_settings()
    token, expires_in = create_access_token(subject="user-123", role="admin", settings=settings)

    assert expires_in == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    payload = decode_access_token(token, settings)
    assert payload["sub"] == "user-123"
    assert payload["role"] == "admin"
    assert payload["type"] == "access"
    assert "jti" in payload


def test_access_token_rejects_wrong_type_expired_invalid_sig_and_bad_sub() -> None:
    """Access token decoder rejects invalid signatures, expiry, wrong type, and bad subjects."""
    settings = _make_settings()
    other_settings = _make_settings("different-secret-key-at-least-32-characters-long")
    now = datetime.now(UTC)

    wrong_type_token = create_password_reset_token("user-123", "abcdef0123456789", settings)
    with pytest.raises(UnauthorizedError, match="Invalid token type"):
        decode_access_token(wrong_type_token, settings)

    expired_token = jwt.encode(
        {
            "sub": "user-123",
            "type": "access",
            "iat": now - timedelta(minutes=20),
            "exp": now - timedelta(minutes=1),
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(UnauthorizedError, match="Invalid or expired"):
        decode_access_token(expired_token, settings)

    valid_other_sig, _ = create_access_token("user-123", "user", other_settings)
    with pytest.raises(UnauthorizedError, match="Invalid or expired"):
        decode_access_token(valid_other_sig, settings)

    empty_sub_token = jwt.encode(
        {
            "sub": "",
            "type": "access",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(UnauthorizedError, match="Invalid token subject"):
        decode_access_token(empty_sub_token, settings)


def test_password_reset_token_round_trip() -> None:
    """Password reset tokens decode back to their subject and password fingerprint."""
    settings = _make_settings()
    fp = password_fingerprint(hash_password("TempPassword123!"))
    token = create_password_reset_token(subject="user-456", pwd_fingerprint=fp, settings=settings)

    subject, decoded_fp = decode_password_reset_token(token, settings)
    assert subject == "user-456"
    assert decoded_fp == fp


def test_password_reset_token_rejects_wrong_type_expired_and_invalid_claims() -> None:
    """Reset token decoder rejects access tokens, expired JWTs, bad sigs, and blank claims."""
    settings = _make_settings()
    other_settings = _make_settings("another-secret-key-at-least-32-characters-long!!")
    now = datetime.now(UTC)

    access_token, _ = create_access_token("user-456", "user", settings)
    with pytest.raises(BadRequestError, match="Invalid or expired"):
        # Access token lacks the required `fp` claim.
        decode_password_reset_token(access_token, settings)

    wrong_type_with_fp = jwt.encode(
        {
            "sub": "user-456",
            "fp": "0123456789abcdef",
            "type": "access",
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(BadRequestError, match="Invalid password reset token type"):
        decode_password_reset_token(wrong_type_with_fp, settings)

    expired_token = jwt.encode(
        {
            "sub": "user-456",
            "fp": "0123456789abcdef",
            "type": "password_reset",
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(minutes=1),
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(BadRequestError, match="Invalid or expired"):
        decode_password_reset_token(expired_token, settings)

    other_sig_token = create_password_reset_token("user-456", "0123456789abcdef", other_settings)
    with pytest.raises(BadRequestError, match="Invalid or expired"):
        decode_password_reset_token(other_sig_token, settings)

    blank_subject = jwt.encode(
        {
            "sub": "",
            "fp": "0123456789abcdef",
            "type": "password_reset",
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(BadRequestError, match="subject"):
        decode_password_reset_token(blank_subject, settings)

    blank_fp = jwt.encode(
        {
            "sub": "user-456",
            "fp": "",
            "type": "password_reset",
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(BadRequestError, match="fingerprint"):
        decode_password_reset_token(blank_fp, settings)
