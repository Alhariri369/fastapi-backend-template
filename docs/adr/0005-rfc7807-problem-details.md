# ADR-0005: RFC 7807 Problem Details for Errors

- **Status**: Accepted
- **Date**: 2026-12-27

## Context

By default, FastAPI returns `{"detail": "..."}` for `HTTPException`, a list of validation dicts `{"detail": [...]}` for `422` errors, and plain text `Internal Server Error` for unhandled `500` exceptions. API consumers end up writing fragile error-parsing code to handle inconsistent shapes, and correlating a client bug report to server logs is awkward without a request identifier.

## Decision

We standardize **all** error responses on **RFC 7807 Problem Details** (`Content-Type: application/problem+json`), registered centrally in `src/app/core/exceptions.py`:

```json
{
  "type": "urn:problem:not-found",
  "title": "Not Found",
  "status": 404,
  "detail": "Task 550e8400-e29b-41d4-a716-446655440000 not found.",
  "instance": "/api/v1/tasks/550e8400-e29b-41d4-a716-446655440000",
  "request_id": "4b6d8f2c1a904e52b7e1d0f9c2a8e314"
}
```

- `AppError` subclasses map cleanly to problem URNs (`urn:problem:bad-request`, `urn:problem:unauthorized`, `urn:problem:forbidden`, `urn:problem:not-found`, `urn:problem:conflict`, `urn:problem:service-unavailable`).
- `StarletteHTTPException`, `RequestValidationError` (422), and unhandled `Exception` (500) are all formatted consistently.
- `422` validation errors include an `errors` list whose items are safely JSON-serialized even when Pydantic's `ctx` holds an `Exception` object.
- Unhandled `500` errors log the full traceback internally with `structlog` (bound to `request_id`) and return a generic safe message to clients.

## Consequences

### Positive
- Every API error shares one predictable JSON schema across HTTP, validation, domain, and unexpected errors.
- Clients and support engineers can share `request_id` (matching the `X-Request-ID` header) to locate exact log entries immediately.
- Zero risk of leaking stack traces, SQL snippets, or secrets in `500` responses.
- Services raise semantic Python exceptions (`NotFoundError`, `ConflictError`) without importing `fastapi.HTTPException`.

### Negative / Tradeoffs
- Slightly more verbose than FastAPI's default `{"detail": "..."}` response.
- Custom SDKs or legacy clients expecting FastAPI's exact default `422` shape should inspect `errors` alongside `detail`.

## Alternatives Considered

- **Default FastAPI error format**: Zero code required, but produces inconsistent shapes across `HTTPException`, `RequestValidationError`, and `500` responses, and omits `request_id`.
- **Custom bespoke `{ "success": false, "error": ... }` envelope**: Reinvents an existing internet standard instead of reusing RFC 7807 (superseded by RFC 9457 with the same wire format).
