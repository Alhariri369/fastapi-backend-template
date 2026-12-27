"""Integration tests for registration, login, token rotation, logout, and password reset."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import create_password_reset_token, hash_token, password_fingerprint
from app.modules.auth.models import RefreshToken
from app.modules.users.models import User
from tests.conftest import DEFAULT_TEST_PASSWORD, InMemoryEmailService, UserFactory


async def _login_json(client: AsyncClient, email: str, password: str) -> dict[str, object]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    payload: dict[str, object] = response.json()
    return payload


async def test_register_normalizes_email_and_rejects_duplicate(client: AsyncClient) -> None:
    """POST /auth/register lowercases email, strips name, and returns 409 on duplicates."""
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "Alice.Example@EXAMPLE.COM",
            "full_name": "  Alice Example  ",
            "password": DEFAULT_TEST_PASSWORD,
        },
    )
    assert response.status_code == 201
    user_data = response.json()
    assert user_data["email"] == "alice.example@example.com"
    assert user_data["full_name"] == "Alice Example"
    assert user_data["role"] == "user"
    assert user_data["is_active"] is True
    assert "hashed_password" not in user_data

    duplicate = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice.example@example.com",
            "full_name": "Alice Again",
            "password": DEFAULT_TEST_PASSWORD,
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["type"] == "urn:problem:conflict"


async def test_login_json_valid_invalid_and_inactive(
    client: AsyncClient,
    user_factory: UserFactory,
) -> None:
    """POST /auth/login issues tokens for active users and returns 401 otherwise."""
    active = await user_factory(email="active@example.com", password=DEFAULT_TEST_PASSWORD)
    await user_factory(
        email="inactive@example.com",
        password=DEFAULT_TEST_PASSWORD,
        is_active=False,
    )

    ok = await client.post(
        "/api/v1/auth/login",
        json={"email": active.email.upper(), "password": DEFAULT_TEST_PASSWORD},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and body["access_token"]
    assert isinstance(body["refresh_token"], str) and body["refresh_token"]
    assert body["expires_in"] > 0

    wrong_password = await client.post(
        "/api/v1/auth/login",
        json={"email": active.email, "password": "WrongPassword999!"},
    )
    assert wrong_password.status_code == 401

    unknown_email = await client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.com", "password": DEFAULT_TEST_PASSWORD},
    )
    assert unknown_email.status_code == 401

    inactive_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": DEFAULT_TEST_PASSWORD},
    )
    assert inactive_resp.status_code == 401


async def test_login_oauth2_form_endpoint(
    client: AsyncClient,
    regular_user: User,
) -> None:
    """POST /auth/token accepts OAuth2 form credentials and rejects invalid ones."""
    ok = await client.post(
        "/api/v1/auth/token",
        data={"username": regular_user.email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["refresh_token"]

    bad = await client.post(
        "/api/v1/auth/token",
        data={"username": regular_user.email, "password": "invalid"},
    )
    assert bad.status_code == 401


async def test_refresh_rotation_and_reuse_detection_revokes_family(
    client: AsyncClient,
    regular_user: User,
) -> None:
    """Reusing a rotated refresh token returns 401 and revokes the whole token family."""
    initial = await _login_json(client, regular_user.email, DEFAULT_TEST_PASSWORD)
    refresh_v1 = str(initial["refresh_token"])

    rotated = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_v1})
    assert rotated.status_code == 200
    refresh_v2 = rotated.json()["refresh_token"]
    assert refresh_v2 != refresh_v1

    # Replaying the already-rotated v1 token must fail AND poison the family.
    reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_v1})
    assert reuse.status_code == 401
    assert "reuse" in reuse.json()["detail"].lower()

    # Even the newest v2 token in that same family must now fail.
    after_reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_v2})
    assert after_reuse.status_code == 401


async def test_refresh_rejects_unknown_expired_and_inactive_user_tokens(
    client: AsyncClient,
    db_session: AsyncSession,
    regular_user: User,
) -> None:
    """POST /auth/refresh rejects unknown, expired, and inactive-user refresh tokens."""
    unknown = await client.post("/api/v1/auth/refresh", json={"refresh_token": "does-not-exist"})
    assert unknown.status_code == 401

    login_data = await _login_json(client, regular_user.email, DEFAULT_TEST_PASSWORD)
    raw_token = str(login_data["refresh_token"])
    record = (
        await db_session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token))
        )
    ).scalar_one()
    record.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.commit()

    expired = await client.post("/api/v1/auth/refresh", json={"refresh_token": raw_token})
    assert expired.status_code == 401
    assert "expired" in expired.json()["detail"].lower()

    # Fresh token for a user who is subsequently deactivated should fail and be revoked.
    login_data_2 = await _login_json(client, regular_user.email, DEFAULT_TEST_PASSWORD)
    raw_token_2 = str(login_data_2["refresh_token"])
    regular_user.is_active = False
    await db_session.commit()

    deactivated = await client.post("/api/v1/auth/refresh", json={"refresh_token": raw_token_2})
    assert deactivated.status_code == 401


async def test_logout_and_unknown_token_safe(
    client: AsyncClient,
    regular_user: User,
) -> None:
    """POST /auth/logout revokes the provided token and tolerates unknown tokens."""
    tokens = await _login_json(client, regular_user.email, DEFAULT_TEST_PASSWORD)
    refresh_token = str(tokens["refresh_token"])

    resp = await client.post("/api/v1/auth/logout", json={"refresh_token": refresh_token})
    assert resp.status_code == 200

    refresh_after_logout = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert refresh_after_logout.status_code == 401

    unknown_logout = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": "totally-unknown-token"},
    )
    assert unknown_logout.status_code == 200


async def test_logout_all_revokes_only_current_user_sessions(
    client: AsyncClient,
    regular_user: User,
    admin_user: User,
) -> None:
    """POST /auth/logout-all revokes all active sessions for the caller only."""
    user_session_1 = await _login_json(client, regular_user.email, DEFAULT_TEST_PASSWORD)
    user_session_2 = await _login_json(client, regular_user.email, DEFAULT_TEST_PASSWORD)
    admin_session = await _login_json(client, admin_user.email, DEFAULT_TEST_PASSWORD)

    headers = {"Authorization": f"Bearer {user_session_1['access_token']}"}
    resp = await client.post("/api/v1/auth/logout-all", headers=headers)
    assert resp.status_code == 200

    for session in (user_session_1, user_session_2):
        check = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": session["refresh_token"]},
        )
        assert check.status_code == 401

    admin_check = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": admin_session["refresh_token"]},
    )
    assert admin_check.status_code == 200


async def test_forgot_and_reset_password_full_flow(
    client: AsyncClient,
    email_service: InMemoryEmailService,
    regular_user: User,
    user_factory: UserFactory,
    settings: Settings,
) -> None:
    """Forgot-password never leaks account status; reset-password is single-use."""
    await user_factory(email="inactive-reset@example.com", is_active=False)

    missing_resp = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nobody@example.com"},
    )
    inactive_resp = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "inactive-reset@example.com"},
    )
    assert missing_resp.status_code == 202
    assert inactive_resp.status_code == 202
    assert email_service.sent_emails == []

    # Mint an active session before reset to verify all refresh tokens are revoked.
    existing_session = await _login_json(client, regular_user.email, DEFAULT_TEST_PASSWORD)

    ok_resp = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": regular_user.email.upper()},
    )
    assert ok_resp.status_code == 202
    assert len(email_service.sent_emails) == 1

    sent = email_service.sent_emails[0]
    assert sent.to_email == regular_user.email
    assert sent.full_name == regular_user.full_name
    query = parse_qs(urlsplit(sent.reset_url).query)
    assert query["token"] == [sent.token]

    new_password = "BrandNewStrongPassword456!"
    reset_resp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": sent.token, "new_password": new_password},
    )
    assert reset_resp.status_code == 200

    # Old password fails, new password succeeds.
    old_login = await client.post(
        "/api/v1/auth/login",
        json={"email": regular_user.email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert old_login.status_code == 401
    new_login = await client.post(
        "/api/v1/auth/login",
        json={"email": regular_user.email, "password": new_password},
    )
    assert new_login.status_code == 200

    # Existing refresh token was revoked during password reset.
    revoked_refresh = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": existing_session["refresh_token"]},
    )
    assert revoked_refresh.status_code == 401

    # Reusing the same reset token must fail because password fingerprint changed.
    replay = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": sent.token, "new_password": "AnotherPassword789!"},
    )
    assert replay.status_code == 400

    # Non-UUID subject and nonexistent user tokens also return 400.
    bad_sub_token = create_password_reset_token(
        subject="not-a-uuid",
        pwd_fingerprint=password_fingerprint(regular_user.hashed_password),
        settings=settings,
    )
    assert (
        await client.post(
            "/api/v1/auth/reset-password",
            json={"token": bad_sub_token, "new_password": "AnotherPassword789!"},
        )
    ).status_code == 400

    missing_user_token = create_password_reset_token(
        subject=str(UUID(int=999)),
        pwd_fingerprint=password_fingerprint(regular_user.hashed_password),
        settings=settings,
    )
    assert (
        await client.post(
            "/api/v1/auth/reset-password",
            json={"token": missing_user_token, "new_password": "AnotherPassword789!"},
        )
    ).status_code == 400
