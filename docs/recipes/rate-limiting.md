# Recipe: Rate Limiting with SlowAPI

This template omits rate limiting from the default dependencies so local dev stays minimal and multi-worker apps aren't surprised by in-memory limits. When exposing your API to the public internet—especially `/api/v1/auth/*` endpoints—adding [SlowAPI](https://slowapi.readthedocs.io/) is strongly recommended.

---

## 1. Install SlowAPI (and Optional Redis Client)

```bash
# In-memory default (single process / dev)
uv add slowapi

# Recommended for multi-worker or multi-instance production deployments
uv add redis
```

---

## 2. Add Settings to `src/app/core/config.py`

Add optional environment toggles to `Settings`:

```python
RATE_LIMIT_ENABLED: bool = True
RATE_LIMIT_STORAGE_URI: str = "memory://"  # e.g. "redis://localhost:6379/0"
```

In `.env`:

```env
RATE_LIMIT_ENABLED=true
# Single process / local dev:
RATE_LIMIT_STORAGE_URI=memory://
# Production (shared across Uvicorn workers & replicas):
# RATE_LIMIT_STORAGE_URI=redis://redis:6379/0
```

> **Important:** With `uvicorn --workers 2` (the default `Dockerfile` command), `memory://` tracks counts *per worker process*. Always use Redis (or enforce limits at your API gateway / reverse proxy) in multi-worker production environments.

---

## 3. Create `src/app/core/rate_limit.py`

```python
"""Optional SlowAPI rate limiting setup with RFC 7807 429 responses."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import Settings


def create_limiter(settings: Settings) -> Limiter:
    """Create a configured SlowAPI limiter instance."""
    return Limiter(
        key_func=get_remote_address,
        default_limits=["120/minute"],
        storage_uri=settings.RATE_LIMIT_STORAGE_URI,
        enabled=settings.RATE_LIMIT_ENABLED,
        headers_enabled=True,
    )


def register_rate_limiter(app: FastAPI, settings: Settings) -> Limiter:
    """Attach SlowAPI limiter and an RFC 7807 429 handler to ``app``."""
    limiter = create_limiter(settings)
    app.state.limiter = limiter

    async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        body = {
            "type": "urn:problem:too-many-requests",
            "title": "Too Many Requests",
            "status": 429,
            "detail": f"Rate limit exceeded: {exc.detail}",
            "instance": str(request.url.path),
            "request_id": request_id,
        }
        response = JSONResponse(
            status_code=429,
            content=body,
            media_type="application/problem+json",
        )
        # Attach Retry-After / X-RateLimit-* headers when available
        return request.app.state.limiter._inject_headers(response, request.state.view_rate_limit)

    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)
    return limiter
```

Call `register_rate_limiter(app, resolved_settings)` inside `create_app()` in `src/app/main.py`.

---

## 4. Apply Tighter Limits on Auth Endpoints

Import your limiter (or configure a shared module-level limiter) and decorate sensitive endpoints in `src/app/modules/auth/router.py`:

```python
@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute")
async def login(request: Request, payload: LoginRequest, ...) -> TokenResponse:
    ...
```

> Note: SlowAPI requires `request: Request` in the route signature and a `response: Response` parameter when `headers_enabled=True` on routes returning plain dicts/models.

Recommended starting limits:
- `POST /api/v1/auth/login` & `/token`: `10/minute`
- `POST /api/v1/auth/register`: `5/minute`
- `POST /api/v1/auth/forgot-password`: `3/minute`
- `POST /api/v1/auth/reset-password`: `5/minute`
- General API routes: `120/minute`

---

## 5. Reverse Proxy Tip

If your API sits behind Nginx, Caddy, Cloudflare, or a Kubernetes Ingress, `request.client.host` is the proxy IP—not the user's IP. Configure Uvicorn with `--proxy-headers` and `--forwarded-allow-ips` (scoped strictly to your proxy network) so `get_remote_address` sees the real client IP.
