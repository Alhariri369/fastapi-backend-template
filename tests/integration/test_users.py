"""Integration tests for user profile, password change, cascade delete, and admin RBAC/CRUD."""

from __future__ import annotations

from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import create_access_token
from app.modules.auth.models import RefreshToken
from app.modules.tasks.models import Task
from app.modules.users.models import User, UserRole
from tests.conftest import DEFAULT_TEST_PASSWORD, UserFactory


async def test_get_me_auth_cases(
    client: AsyncClient,
    db_session: AsyncSession,
    regular_user: User,
    user_headers: dict[str, str],
    settings: Settings,
) -> None:
    """GET /users/me succeeds for active users and rejects missing, invalid, or inactive users."""
    ok = await client.get("/api/v1/users/me", headers=user_headers)
    assert ok.status_code == 200
    assert ok.json()["email"] == regular_user.email

    assert (await client.get("/api/v1/users/me")).status_code == 401
    assert (
        await client.get("/api/v1/users/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    ).status_code == 401

    non_uuid_token, _ = create_access_token("not-a-uuid", "user", settings)
    assert (
        await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {non_uuid_token}"})
    ).status_code == 401

    missing_user_token, _ = create_access_token(str(UUID(int=404)), "user", settings)
    assert (
        await client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {missing_user_token}"},
        )
    ).status_code == 401

    regular_user.is_active = False
    await db_session.commit()
    assert (await client.get("/api/v1/users/me", headers=user_headers)).status_code == 401


async def test_update_me_updates_profile_and_prevents_role_escalation(
    client: AsyncClient,
    regular_user: User,
    user_headers: dict[str, str],
    user_factory: UserFactory,
) -> None:
    """PATCH /users/me updates name/email, rejects duplicate email, and ignores role field."""
    other = await user_factory(email="taken@example.com")

    updated = await client.patch(
        "/api/v1/users/me",
        headers=user_headers,
        json={
            "full_name": "  Updated Name  ",
            "email": "NEW.EMAIL@EXAMPLE.COM",
            "role": "admin",
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["full_name"] == "Updated Name"
    assert body["email"] == "new.email@example.com"
    assert body["role"] == "user"

    # Keeping the same email is allowed.
    same_email = await client.patch(
        "/api/v1/users/me",
        headers=user_headers,
        json={"email": "new.email@example.com"},
    )
    assert same_email.status_code == 200

    # Taking another user's email returns 409.
    conflict = await client.patch(
        "/api/v1/users/me",
        headers=user_headers,
        json={"email": other.email},
    )
    assert conflict.status_code == 409
    assert regular_user.role == UserRole.USER


async def test_change_password_validates_current_and_revokes_tokens(
    client: AsyncClient,
    regular_user: User,
    user_headers: dict[str, str],
) -> None:
    """PUT /users/me/password rejects wrong current password and revokes active refresh tokens."""
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": regular_user.email, "password": DEFAULT_TEST_PASSWORD},
    )
    refresh_token = login_resp.json()["refresh_token"]

    wrong = await client.put(
        "/api/v1/users/me/password",
        headers=user_headers,
        json={"current_password": "WrongPassword123!", "new_password": "NewPassword456!"},
    )
    assert wrong.status_code == 400

    ok = await client.put(
        "/api/v1/users/me/password",
        headers=user_headers,
        json={"current_password": DEFAULT_TEST_PASSWORD, "new_password": "NewPassword456!"},
    )
    assert ok.status_code == 200

    # Previously issued refresh token is now revoked.
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    ).status_code == 401

    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": regular_user.email, "password": DEFAULT_TEST_PASSWORD},
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": regular_user.email, "password": "NewPassword456!"},
        )
    ).status_code == 200


async def test_delete_me_cascades_tasks_and_refresh_tokens(
    client: AsyncClient,
    db_session: AsyncSession,
    regular_user: User,
    user_headers: dict[str, str],
) -> None:
    """DELETE /users/me removes the user plus owned tasks and refresh tokens."""
    await client.post(
        "/api/v1/auth/login",
        json={"email": regular_user.email, "password": DEFAULT_TEST_PASSWORD},
    )
    task_resp = await client.post(
        "/api/v1/tasks",
        headers=user_headers,
        json={"title": "Cascade me"},
    )
    assert task_resp.status_code == 201

    deleted = await client.delete("/api/v1/users/me", headers=user_headers)
    assert deleted.status_code == 204

    user_id = regular_user.id
    db_session.expire_all()
    assert await db_session.get(User, user_id) is None
    tasks = (await db_session.execute(select(Task).where(Task.owner_id == user_id))).scalars().all()
    tokens = (
        (await db_session.execute(select(RefreshToken).where(RefreshToken.user_id == user_id)))
        .scalars()
        .all()
    )
    assert tasks == []
    assert tokens == []

    # Old access token now fails since user no longer exists.
    assert (await client.get("/api/v1/users/me", headers=user_headers)).status_code == 401


async def test_regular_user_forbidden_on_all_admin_user_endpoints(
    client: AsyncClient,
    regular_user: User,
    user_headers: dict[str, str],
) -> None:
    """Regular users receive 403 Forbidden on every admin /users endpoint."""
    assert (await client.get("/api/v1/users", headers=user_headers)).status_code == 403
    assert (
        await client.post(
            "/api/v1/users",
            headers=user_headers,
            json={
                "email": "new@example.com",
                "full_name": "New",
                "password": DEFAULT_TEST_PASSWORD,
            },
        )
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/users/{regular_user.id}", headers=user_headers)
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/users/{regular_user.id}",
            headers=user_headers,
            json={"role": "admin"},
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/users/{regular_user.id}", headers=user_headers)
    ).status_code == 403


async def test_admin_user_crud_filters_and_self_delete_guard(
    client: AsyncClient,
    admin_user: User,
    admin_headers: dict[str, str],
    user_factory: UserFactory,
) -> None:
    """Admin can list/filter/search, create, get, update, and delete users except self."""
    await user_factory(email="alice_50%@example.com", full_name="Alice Searchable")
    await user_factory(email="bob@example.com", full_name="Bob Builder", role=UserRole.ADMIN)

    # Search with literal LIKE wildcards matches only the intended account.
    search_resp = await client.get(
        "/api/v1/users",
        headers=admin_headers,
        params={"search": "alice_50%"},
    )
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1
    assert search_resp.json()["items"][0]["email"] == "alice_50%@example.com"

    # Role filtering + pagination metadata.
    admins_resp = await client.get(
        "/api/v1/users",
        headers=admin_headers,
        params={"role": "admin", "page": 1, "page_size": 1},
    )
    assert admins_resp.status_code == 200
    admins_body = admins_resp.json()
    assert admins_body["total"] == 2
    assert admins_body["pages"] == 2
    assert admins_body["has_next"] is True
    assert admins_body["has_prev"] is False
    assert len(admins_body["items"]) == 1

    # Admin create (201) and duplicate (409).
    create_payload = {
        "email": "Created@EXAMPLE.com",
        "full_name": "Created User",
        "password": DEFAULT_TEST_PASSWORD,
        "role": "user",
        "is_active": True,
    }
    created = await client.post("/api/v1/users", headers=admin_headers, json=create_payload)
    assert created.status_code == 201
    created_id = created.json()["id"]
    assert created.json()["email"] == "created@example.com"

    dup = await client.post("/api/v1/users", headers=admin_headers, json=create_payload)
    assert dup.status_code == 409

    # Get (200 and 404).
    fetched = await client.get(f"/api/v1/users/{created_id}", headers=admin_headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == created_id

    missing = await client.get(f"/api/v1/users/{UUID(int=9999)}", headers=admin_headers)
    assert missing.status_code == 404

    # Log in as created user, then deactivate via admin patch to verify session revocation.
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "created@example.com", "password": DEFAULT_TEST_PASSWORD},
    )
    created_refresh = login_resp.json()["refresh_token"]

    patched = await client.patch(
        f"/api/v1/users/{created_id}",
        headers=admin_headers,
        json={
            "email": "renamed@example.com",
            "full_name": "Renamed User",
            "password": "AdminResetPassword123!",
            "role": "admin",
            "is_active": False,
        },
    )
    assert patched.status_code == 200
    patched_body = patched.json()
    assert patched_body["email"] == "renamed@example.com"
    assert patched_body["full_name"] == "Renamed User"
    assert patched_body["role"] == "admin"
    assert patched_body["is_active"] is False

    # Duplicate email on admin patch returns 409.
    conflict_patch = await client.patch(
        f"/api/v1/users/{created_id}",
        headers=admin_headers,
        json={"email": admin_user.email},
    )
    assert conflict_patch.status_code == 409

    # Refresh token was revoked on password change / deactivation.
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": created_refresh})
    ).status_code == 401

    # Self-delete guard returns 400.
    self_delete = await client.delete(f"/api/v1/users/{admin_user.id}", headers=admin_headers)
    assert self_delete.status_code == 400

    # Deleting another user returns 204 and subsequent GET returns 404.
    deleted = await client.delete(f"/api/v1/users/{created_id}", headers=admin_headers)
    assert deleted.status_code == 204
    assert (
        await client.get(f"/api/v1/users/{created_id}", headers=admin_headers)
    ).status_code == 404
