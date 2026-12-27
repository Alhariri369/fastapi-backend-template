"""Integration tests for liveness and readiness health probes."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.exc import OperationalError

from app.core.exceptions import PROBLEM_MEDIA_TYPE
from app.db.session import get_db


async def test_liveness_probe(client: AsyncClient) -> None:
    """GET /health/live returns 200 OK with static liveness payload."""
    response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_probe_ok(client: AsyncClient) -> None:
    """GET /health/ready returns 200 OK when the database executes SELECT 1."""
    response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


async def test_readiness_probe_database_failure_returns_503_problem_json(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    """GET /health/ready returns RFC 7807 503 when database execution fails."""

    class FailingSession:
        async def execute(self, _statement: object) -> None:
            raise OperationalError("SELECT 1", {}, RuntimeError("connection dropped"))

    async def override_get_db() -> AsyncGenerator[FailingSession, None]:
        yield FailingSession()

    app.dependency_overrides[get_db] = override_get_db
    try:
        response = await client.get("/health/ready")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)
    body = response.json()
    assert body["type"] == "urn:problem:service-unavailable"
    assert body["title"] == "Service Unavailable"
    assert body["status"] == 503
    assert body["instance"] == "/health/ready"
    assert body["request_id"] == response.headers["X-Request-ID"]
