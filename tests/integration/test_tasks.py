"""Integration tests for task CRUD, ownership enforcement, filtering, sorting, and pagination."""

from __future__ import annotations

from uuid import UUID

from httpx import AsyncClient

from app.core.config import Settings
from app.core.exceptions import PROBLEM_MEDIA_TYPE
from app.core.security import create_access_token
from app.modules.users.models import User
from tests.conftest import UserFactory


def _headers_for(user: User, settings: Settings) -> dict[str, str]:
    token, _ = create_access_token(str(user.id), user.role.value, settings)
    return {"Authorization": f"Bearer {token}"}


async def test_task_crud_and_clearing_nullable_fields(
    client: AsyncClient,
    regular_user: User,
    user_headers: dict[str, str],
) -> None:
    """Tasks support empty list, create, get, partial patch with explicit nulls, and delete."""
    empty = await client.get("/api/v1/tasks", headers=user_headers)
    assert empty.status_code == 200
    assert empty.json() == {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 20,
        "pages": 0,
        "has_next": False,
        "has_prev": False,
    }

    created = await client.post(
        "/api/v1/tasks",
        headers=user_headers,
        json={
            "title": "  Ship v1 API  ",
            "description": "Write docs and verify migrations",
            "status": "in_progress",
            "priority": "high",
            "due_date": "2027-01-15T12:00:00Z",
        },
    )
    assert created.status_code == 201
    task = created.json()
    task_id = task["id"]
    assert task["title"] == "Ship v1 API"
    assert task["description"] == "Write docs and verify migrations"
    assert task["status"] == "in_progress"
    assert task["priority"] == "high"
    assert task["due_date"] is not None
    assert task["owner_id"] == str(regular_user.id)

    fetched = await client.get(f"/api/v1/tasks/{task_id}", headers=user_headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == task_id

    missing = await client.get(f"/api/v1/tasks/{UUID(int=777)}", headers=user_headers)
    assert missing.status_code == 404

    # Omitted fields remain unchanged; explicit nulls clear nullable columns.
    patched = await client.patch(
        f"/api/v1/tasks/{task_id}",
        headers=user_headers,
        json={"description": None, "due_date": None, "status": "done"},
    )
    assert patched.status_code == 200
    patched_body = patched.json()
    assert patched_body["title"] == "Ship v1 API"
    assert patched_body["priority"] == "high"
    assert patched_body["status"] == "done"
    assert patched_body["description"] is None
    assert patched_body["due_date"] is None

    deleted = await client.delete(f"/api/v1/tasks/{task_id}", headers=user_headers)
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/tasks/{task_id}", headers=user_headers)).status_code == 404


async def test_task_ownership_and_admin_access(
    client: AsyncClient,
    regular_user: User,
    user_headers: dict[str, str],
    admin_headers: dict[str, str],
    user_factory: UserFactory,
    settings: Settings,
) -> None:
    """Users only access their own tasks while admins can inspect, filter, modify, and delete."""
    user_b = await user_factory(email="userb@example.com", full_name="User B")
    user_b_headers = _headers_for(user_b, settings)

    task_a = (
        await client.post("/api/v1/tasks", headers=user_headers, json={"title": "User A task"})
    ).json()
    task_b = (
        await client.post("/api/v1/tasks", headers=user_b_headers, json={"title": "User B task"})
    ).json()

    # User B cannot read, update, or delete User A's task.
    get_a_by_b = await client.get(f"/api/v1/tasks/{task_a['id']}", headers=user_b_headers)
    assert get_a_by_b.status_code == 403
    assert (
        await client.patch(
            f"/api/v1/tasks/{task_a['id']}",
            headers=user_b_headers,
            json={"title": "Hijacked"},
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/tasks/{task_a['id']}", headers=user_b_headers)
    ).status_code == 403

    # Regular user passing another user's owner_id still sees only their own tasks.
    scoped_list = await client.get(
        "/api/v1/tasks",
        headers=user_b_headers,
        params={"owner_id": str(regular_user.id)},
    )
    assert scoped_list.status_code == 200
    assert [item["id"] for item in scoped_list.json()["items"]] == [task_b["id"]]

    # Admin sees all tasks and can filter by owner_id.
    admin_all = await client.get("/api/v1/tasks", headers=admin_headers)
    assert admin_all.status_code == 200
    assert admin_all.json()["total"] == 2

    admin_filtered = await client.get(
        "/api/v1/tasks",
        headers=admin_headers,
        params={"owner_id": str(regular_user.id)},
    )
    assert admin_filtered.status_code == 200
    assert [item["id"] for item in admin_filtered.json()["items"]] == [task_a["id"]]

    # Admin can read, update, and delete User A's task.
    get_a_by_admin = await client.get(f"/api/v1/tasks/{task_a['id']}", headers=admin_headers)
    assert get_a_by_admin.status_code == 200
    assert (
        await client.patch(
            f"/api/v1/tasks/{task_a['id']}",
            headers=admin_headers,
            json={"title": "Admin Updated"},
        )
    ).status_code == 200
    assert (
        await client.delete(f"/api/v1/tasks/{task_a['id']}", headers=admin_headers)
    ).status_code == 204


async def test_task_filtering_wildcard_search_sorting_and_pagination(
    client: AsyncClient,
    user_headers: dict[str, str],
) -> None:
    """List endpoint supports status/priority filters, safe LIKE search, sorting, and paging."""
    specs = [
        {
            "title": "Alpha task",
            "description": "100% ready_check",
            "status": "todo",
            "priority": "low",
        },
        {
            "title": "Beta item",
            "description": "1000 readyXcheck",
            "status": "in_progress",
            "priority": "high",
        },
        {
            "title": "Gamma report",
            "description": "Quarterly metrics",
            "status": "done",
            "priority": "high",
        },
        {
            "title": "Delta review",
            "description": "Code audit",
            "status": "todo",
            "priority": "medium",
        },
        {
            "title": "Epsilon deploy",
            "description": "Release notes",
            "status": "todo",
            "priority": "high",
        },
    ]
    for spec in specs:
        resp = await client.post("/api/v1/tasks", headers=user_headers, json=spec)
        assert resp.status_code == 201

    status_filter = await client.get(
        "/api/v1/tasks",
        headers=user_headers,
        params={"status": "todo", "priority": "high"},
    )
    assert status_filter.status_code == 200
    assert [t["title"] for t in status_filter.json()["items"]] == ["Epsilon deploy"]

    # Wildcard characters % and _ must match literally, not as SQL wildcards.
    wildcard = await client.get(
        "/api/v1/tasks",
        headers=user_headers,
        params={"search": "100% READY_CHECK"},
    )
    assert wildcard.status_code == 200
    assert [t["title"] for t in wildcard.json()["items"]] == ["Alpha task"]

    # Title sorting ascending and descending.
    asc = await client.get(
        "/api/v1/tasks",
        headers=user_headers,
        params={"sort_by": "title", "sort_order": "asc"},
    )
    assert asc.status_code == 200
    assert [t["title"] for t in asc.json()["items"]] == [
        "Alpha task",
        "Beta item",
        "Delta review",
        "Epsilon deploy",
        "Gamma report",
    ]

    desc = await client.get(
        "/api/v1/tasks",
        headers=user_headers,
        params={"sort_by": "title", "sort_order": "desc"},
    )
    assert desc.status_code == 200
    assert [t["title"] for t in desc.json()["items"]] == [
        "Gamma report",
        "Epsilon deploy",
        "Delta review",
        "Beta item",
        "Alpha task",
    ]

    # Invalid sort_by fails validation with 422.
    bad_sort = await client.get(
        "/api/v1/tasks",
        headers=user_headers,
        params={"sort_by": "nonexistent_column"},
    )
    assert bad_sort.status_code == 422

    # Pagination metadata across middle page.
    page2 = await client.get(
        "/api/v1/tasks",
        headers=user_headers,
        params={"sort_by": "title", "sort_order": "asc", "page": 2, "page_size": 2},
    )
    assert page2.status_code == 200
    body = page2.json()
    assert body["total"] == 5
    assert body["page"] == 2
    assert body["page_size"] == 2
    assert body["pages"] == 3
    assert body["has_next"] is True
    assert body["has_prev"] is True
    assert [t["title"] for t in body["items"]] == ["Delta review", "Epsilon deploy"]


async def test_task_stats_zero_filled_and_scoped_to_the_caller(
    client: AsyncClient,
    user_headers: dict[str, str],
    admin_headers: dict[str, str],
    user_factory: UserFactory,
    settings: Settings,
) -> None:
    """Stats count by status and priority, honour owner_id for admins only, and need a token."""
    empty = await client.get("/api/v1/tasks/stats", headers=user_headers)
    assert empty.status_code == 200
    assert empty.json() == {
        "total": 0,
        "by_status": {"todo": 0, "in_progress": 0, "done": 0},
        "by_priority": {"low": 0, "medium": 0, "high": 0},
    }

    user_b = await user_factory(email="stats-b@example.com", full_name="Stats B")
    user_b_headers = _headers_for(user_b, settings)
    for spec in (
        {"title": "Stats one", "status": "todo", "priority": "low"},
        {"title": "Stats two", "status": "done", "priority": "high"},
        {"title": "Stats three", "status": "done", "priority": "high"},
    ):
        created = await client.post("/api/v1/tasks", headers=user_headers, json=spec)
        assert created.status_code == 201
    assert (
        await client.post("/api/v1/tasks", headers=user_b_headers, json={"title": "Stats other"})
    ).status_code == 201

    regular = await client.get("/api/v1/tasks/stats", headers=user_headers)
    assert regular.status_code == 200
    assert regular.json() == {
        "total": 3,
        "by_status": {"todo": 1, "in_progress": 0, "done": 2},
        "by_priority": {"low": 1, "medium": 0, "high": 2},
    }

    # Another owner's id is ignored for a regular user, as on the list endpoint.
    ignored = await client.get(
        "/api/v1/tasks/stats",
        headers=user_headers,
        params={"owner_id": str(user_b.id)},
    )
    assert ignored.json() == regular.json()

    admin_all = await client.get("/api/v1/tasks/stats", headers=admin_headers)
    assert admin_all.status_code == 200
    assert admin_all.json()["total"] == 4
    assert admin_all.json()["by_status"] == {"todo": 2, "in_progress": 0, "done": 2}

    admin_scoped = await client.get(
        "/api/v1/tasks/stats",
        headers=admin_headers,
        params={"owner_id": str(user_b.id)},
    )
    assert admin_scoped.status_code == 200
    assert admin_scoped.json() == {
        "total": 1,
        "by_status": {"todo": 1, "in_progress": 0, "done": 0},
        "by_priority": {"low": 0, "medium": 1, "high": 0},
    }

    unauthenticated = await client.get("/api/v1/tasks/stats")
    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)
