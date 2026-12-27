"""Integration tests for middleware headers, RFC 7807 problem responses, and docs routes."""

from __future__ import annotations

import asyncio
from unittest.mock import patch
from uuid import UUID

import pytest
import structlog
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, field_validator

from app.core.exceptions import PROBLEM_MEDIA_TYPE
from app.main import create_app
from tests.conftest import InMemoryEmailService, build_test_settings


def _assert_problem_json(
    response_headers: dict[str, str],
    body: dict[str, object],
    status: int,
) -> None:
    assert response_headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)
    for key in ("type", "title", "status", "detail", "instance", "request_id"):
        assert key in body
    assert body["status"] == status
    assert body["request_id"] == response_headers["x-request-id"]


async def test_request_id_and_security_headers(client: AsyncClient) -> None:
    """Middleware generates/echoes validated X-Request-ID and sets security headers."""
    auto = await client.get("/health/live")
    assert auto.status_code == 200
    generated_id = auto.headers["X-Request-ID"]
    assert len(generated_id) == 32
    assert auto.headers["X-Content-Type-Options"] == "nosniff"
    assert auto.headers["X-Frame-Options"] == "DENY"
    assert auto.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert auto.headers["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"

    valid_id = "req-123.abc_456"
    echoed = await client.get("/health/live", headers={"X-Request-ID": valid_id})
    assert echoed.headers["X-Request-ID"] == valid_id

    for bad_id in ("has spaces", "bad!header", "a" * 129):
        replaced = await client.get("/health/live", headers={"X-Request-ID": bad_id})
        assert replaced.headers["X-Request-ID"] != bad_id
        assert len(replaced.headers["X-Request-ID"]) == 32


async def test_rfc7807_error_shapes_for_401_403_404_422(
    client: AsyncClient,
    user_headers: dict[str, str],
) -> None:
    """401, 403, 404 (route and entity), and 422 responses conform to RFC 7807."""
    # 401 Unauthorized
    resp_401 = await client.get("/api/v1/users/me")
    assert resp_401.status_code == 401
    assert resp_401.headers["WWW-Authenticate"] == "Bearer"
    _assert_problem_json(dict(resp_401.headers), resp_401.json(), 401)
    assert resp_401.json()["type"] == "urn:problem:unauthorized"

    # 403 Forbidden
    resp_403 = await client.get("/api/v1/users", headers=user_headers)
    assert resp_403.status_code == 403
    _assert_problem_json(dict(resp_403.headers), resp_403.json(), 403)
    assert resp_403.json()["type"] == "urn:problem:forbidden"

    # 404 missing route
    resp_404_route = await client.get("/api/v1/does-not-exist")
    assert resp_404_route.status_code == 404
    _assert_problem_json(dict(resp_404_route.headers), resp_404_route.json(), 404)
    assert resp_404_route.json()["type"] == "urn:problem:not-found"

    # 404 missing entity
    resp_404_entity = await client.get(f"/api/v1/tasks/{UUID(int=12345)}", headers=user_headers)
    assert resp_404_entity.status_code == 404
    _assert_problem_json(dict(resp_404_entity.headers), resp_404_entity.json(), 404)
    assert resp_404_entity.json()["type"] == "urn:problem:not-found"

    # 422 Validation Error with errors list
    resp_422 = await client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "full_name": "", "password": "short"},
    )
    assert resp_422.status_code == 422
    body_422 = resp_422.json()
    _assert_problem_json(dict(resp_422.headers), body_422, 422)
    assert body_422["type"] == "urn:problem:validation-error"
    assert isinstance(body_422["errors"], list) and len(body_422["errors"]) >= 1


class _StrictValidationPayload(BaseModel):
    code: str

    @field_validator("code")
    @classmethod
    def must_be_ok(cls, value: str) -> str:
        raise ValueError("custom value failure")


async def test_validation_error_sanitizes_exception_in_ctx(app: FastAPI) -> None:
    """Validation errors carrying non-JSON objects in ctx serialize cleanly."""

    @app.post("/_test/custom-validation")
    async def custom_validation_endpoint(payload: _StrictValidationPayload) -> dict[str, str]:
        return {"code": payload.code}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        response = await test_client.post("/_test/custom-validation", json={"code": "bad"})

    assert response.status_code == 422
    body = response.json()
    assert body["errors"][0]["ctx"]["error"] == "custom value failure"


async def test_unhandled_500_hides_stack_trace_and_includes_request_id(app: FastAPI) -> None:
    """Unhandled exceptions return generic RFC 7807 500 without leaking internals."""

    @app.get("/_test/boom")
    async def boom() -> dict[str, str]:
        raise RuntimeError("super-secret-internal-failure")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as test_client:
        response = await test_client.get("/_test/boom", headers={"X-Request-ID": "boom-trace-1"})

    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "boom-trace-1"
    body = response.json()
    _assert_problem_json(dict(response.headers), body, 500)
    assert body["detail"] == "An unexpected error occurred."
    assert "super-secret-internal-failure" not in response.text
    assert "Traceback" not in response.text


@pytest.mark.parametrize("docs_enabled", [True, False])
async def test_docs_routes_toggle(
    database_url: str,
    email_service: InMemoryEmailService,
    docs_enabled: bool,
) -> None:
    """/docs, /redoc, /scalar, and /openapi.json follow DOCS_ENABLED."""
    settings = build_test_settings(database_url, docs_enabled=docs_enabled)
    docs_app = create_app(settings=settings, email_service=email_service)
    expected_status = 200 if docs_enabled else 404

    async with (
        docs_app.router.lifespan_context(docs_app),
        AsyncClient(transport=ASGITransport(app=docs_app), base_url="http://test") as docs_client,
    ):
        for path in ("/docs", "/redoc", "/scalar", "/openapi.json"):
            response = await docs_client.get(path)
            assert response.status_code == expected_status, (
                f"{path} returned {response.status_code}"
            )


async def test_cors_exposes_request_id_header(client: AsyncClient) -> None:
    """CORS middleware allows configured origins and exposes X-Request-ID."""
    response = await client.get("/health/live", headers={"Origin": "http://localhost:3000"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "X-Request-ID" in response.headers["access-control-expose-headers"]


@pytest.mark.parametrize(
    ("threshold", "warns"),
    [(5.0, True), (10_000.0, False), (0.0, False), (None, False)],
)
async def test_slow_request_warning_follows_the_threshold(
    database_url: str,
    email_service: InMemoryEmailService,
    threshold: float | None,
    warns: bool,
) -> None:
    """A request over SLOW_REQUEST_THRESHOLD_MS warns, and nothing warns when it is unset."""
    slow_app = create_app(
        settings=build_test_settings(database_url, slow_request_threshold_ms=threshold),
        email_service=email_service,
    )

    @slow_app.get("/_test/slow")
    async def slow() -> dict[str, bool]:
        await asyncio.sleep(0.02)
        return {"ok": True}

    warnings: list[tuple[str, dict[str, object], dict[str, object]]] = []

    def record(event: str, **fields: object) -> None:
        # The request id is bound through structlog's contextvars, so the real logger adds it.
        warnings.append((event, fields, structlog.contextvars.get_contextvars()))

    async with (
        slow_app.router.lifespan_context(slow_app),
        AsyncClient(transport=ASGITransport(app=slow_app), base_url="http://test") as slow_client,
    ):
        with patch("app.core.middleware.logger") as log:
            log.warning.side_effect = record
            response = await slow_client.get("/_test/slow")

    assert response.status_code == 200
    assert log.info.call_args.args[0] == "http_request"
    if not warns:
        assert warnings == []
        return
    assert len(warnings) == 1
    event, fields, context = warnings[0]
    assert event == "slow_http_request"
    assert fields["method"] == "GET"
    assert fields["path"] == "/_test/slow"
    assert fields["status_code"] == 200
    assert fields["threshold_ms"] == threshold
    duration_ms = fields["duration_ms"]
    assert isinstance(duration_ms, float)
    assert threshold is not None and duration_ms >= threshold
    assert context["request_id"] == response.headers["x-request-id"]
