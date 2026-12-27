"""Domain exceptions and RFC 7807 (`application/problem+json`) handlers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.middleware import SECURITY_HEADERS

PROBLEM_MEDIA_TYPE = "application/problem+json"

logger = structlog.get_logger(__name__)

_STATUS_ERROR_TYPES: dict[int, str] = {
    400: "urn:problem:bad-request",
    401: "urn:problem:unauthorized",
    403: "urn:problem:forbidden",
    404: "urn:problem:not-found",
    409: "urn:problem:conflict",
    422: "urn:problem:validation-error",
    500: "urn:problem:internal-server-error",
    503: "urn:problem:service-unavailable",
}


class AppError(Exception):
    """Base application exception rendered as an RFC 7807 problem response."""

    status_code: int = 500
    error_type: str = "urn:problem:internal-server-error"
    title: str = "Internal Server Error"

    def __init__(
        self,
        detail: str | None = None,
        *,
        status_code: int | None = None,
        error_type: str | None = None,
        title: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code if status_code is not None else type(self).status_code
        self.error_type = error_type if error_type is not None else type(self).error_type
        self.title = title if title is not None else type(self).title
        self.detail = detail if detail is not None else self.title
        self.headers = headers
        super().__init__(self.detail)


class BadRequestError(AppError):
    """Raised when the client submits invalid input or violates a business rule."""

    status_code = 400
    error_type = "urn:problem:bad-request"
    title = "Bad Request"


class UnauthorizedError(AppError):
    """Raised when authentication fails or credentials are missing."""

    status_code = 401
    error_type = "urn:problem:unauthorized"
    title = "Unauthorized"

    def __init__(
        self,
        detail: str | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        merged_headers = {"WWW-Authenticate": "Bearer"}
        if headers:
            merged_headers.update(headers)
        super().__init__(detail=detail, headers=merged_headers)


class ForbiddenError(AppError):
    """Raised when an authenticated user lacks permission for an action."""

    status_code = 403
    error_type = "urn:problem:forbidden"
    title = "Forbidden"


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    status_code = 404
    error_type = "urn:problem:not-found"
    title = "Not Found"


class ConflictError(AppError):
    """Raised when an operation conflicts with existing state (e.g. duplicate email)."""

    status_code = 409
    error_type = "urn:problem:conflict"
    title = "Conflict"


class ServiceUnavailableError(AppError):
    """Raised when a required dependency (such as the database) is unavailable."""

    status_code = 503
    error_type = "urn:problem:service-unavailable"
    title = "Service Unavailable"


def _get_request_id(request: Request) -> str | None:
    request_id = getattr(request.state, "request_id", None)
    return request_id if isinstance(request_id, str) else None


def _make_json_safe(value: Any) -> Any:
    """Recursively convert non-JSON-native objects (e.g. Exception in Pydantic `ctx`)."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, Mapping):
        return {str(k): _make_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_make_json_safe(item) for item in value]
    return str(value)


def _sanitize_validation_errors(errors: Sequence[Any]) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []
    for err in errors:
        if isinstance(err, Mapping):
            sanitized.append({str(k): _make_json_safe(v) for k, v in err.items()})
        else:
            sanitized.append({"msg": str(err)})
    return sanitized


def _build_problem_response(
    request: Request,
    *,
    status_code: int,
    error_type: str,
    title: str,
    detail: str,
    headers: Mapping[str, str] | None = None,
    errors: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": str(request.url.path),
        "request_id": _get_request_id(request),
    }
    if errors is not None:
        body["errors"] = errors
    return JSONResponse(
        status_code=status_code,
        content=body,
        headers=dict(headers) if headers else None,
        media_type=PROBLEM_MEDIA_TYPE,
    )


def _status_title(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "HTTP Error"


def register_exception_handlers(app: FastAPI) -> None:
    """Register RFC 7807 exception handlers for application and framework errors."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _build_problem_response(
            request,
            status_code=exc.status_code,
            error_type=exc.error_type,
            title=exc.title,
            detail=exc.detail,
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        error_type = _STATUS_ERROR_TYPES.get(exc.status_code, f"urn:problem:http-{exc.status_code}")
        return _build_problem_response(
            request,
            status_code=exc.status_code,
            error_type=error_type,
            title=_status_title(exc.status_code),
            detail=detail,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return _build_problem_response(
            request,
            status_code=422,
            error_type="urn:problem:validation-error",
            title="Validation Error",
            detail="Request validation failed.",
            errors=_sanitize_validation_errors(exc.errors()),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = _get_request_id(request)
        logger.exception(
            "unhandled_exception",
            path=request.url.path,
            method=request.method,
            request_id=request_id,
            exc_info=exc,
        )
        # Starlette's ServerErrorMiddleware sits outside user middleware, so copy
        # baseline security headers and X-Request-ID directly onto the 500 response.
        headers = dict(SECURITY_HEADERS)
        if request_id is not None:
            headers["X-Request-ID"] = request_id
        return _build_problem_response(
            request,
            status_code=500,
            error_type="urn:problem:internal-server-error",
            title="Internal Server Error",
            detail="An unexpected error occurred.",
            headers=headers,
        )
