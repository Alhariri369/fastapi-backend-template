# Recipe: Observability (Sentry, OpenTelemetry & Prometheus)

Out of the box, this template already provides:
- Structured `structlog` logs (pretty console in dev/test, JSON in staging/production)
- Correlation IDs via `X-Request-ID` (`RequestIDMiddleware`) bound into every log line and RFC 7807 error response
- Liveness (`/health/live`) and readiness (`/health/ready`) probes

When you deploy to staging or production, layer on whichever observability tools your team already uses—no need to install all three.

---

## 1. Error Tracking with Sentry

```bash
uv add "sentry-sdk[fastapi]"
```

Add optional settings in `src/app/core/config.py`:

```python
SENTRY_DSN: str | None = None
SENTRY_TRACES_SAMPLE_RATE: float = 0.1
```

Initialize Sentry at the start of `create_app()` in `src/app/main.py` (only when configured):

```python
import sentry_sdk

if resolved_settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=resolved_settings.SENTRY_DSN,
        environment=resolved_settings.ENVIRONMENT,
        release=resolved_settings.APP_VERSION,
        traces_sample_rate=resolved_settings.SENTRY_TRACES_SAMPLE_RATE,
        send_default_pii=False,
    )
```

> Tip: In your unhandled exception handler (`src/app/core/exceptions.py`), Sentry's FastAPI integration captures `500` errors automatically—keeping `request_id` in `structlog` makes linking Sentry events to JSON logs effortless.

---

## 2. Distributed Tracing with OpenTelemetry

```bash
uv add opentelemetry-api \
       opentelemetry-sdk \
       opentelemetry-exporter-otlp \
       opentelemetry-instrumentation-fastapi \
       opentelemetry-instrumentation-sqlalchemy
```

Add optional settings:

```python
OTEL_ENABLED: bool = False
OTEL_EXPORTER_OTLP_ENDPOINT: str | None = None  # e.g. "http://otel-collector:4317"
```

Create a small helper `src/app/core/telemetry.py`:

```python
"""Opt-in OpenTelemetry tracing setup."""

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings


def configure_telemetry(app: FastAPI, engine: AsyncEngine, settings: Settings) -> None:
    """Enable OTLP tracing for FastAPI requests and SQLAlchemy queries."""
    if not settings.OTEL_ENABLED:
        return

    resource = Resource.create(
        {
            "service.name": settings.APP_NAME,
            "service.version": settings.APP_VERSION,
            "deployment.environment": settings.ENVIRONMENT,
        }
    )
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=settings.OTEL_EXPORTER_OTLP_ENDPOINT)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    FastAPIInstrumentor.instrument_app(app)
    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)
```

Call `configure_telemetry(app, engine, resolved_settings)` inside `lifespan()` after the engine is created.

---

## 3. Prometheus Metrics

```bash
uv add prometheus-fastapi-instrumentator
```

Expose `/metrics` behind an environment flag (`METRICS_ENABLED: bool = False` in `Settings`):

```python
from prometheus_fastapi_instrumentator import Instrumentator

if resolved_settings.METRICS_ENABLED:
    Instrumentator().instrument(app).expose(
        app,
        endpoint="/metrics",
        include_in_schema=False,
    )
```

> **Security note:** Restrict `/metrics` at your reverse proxy or Kubernetes network policy so internal route cardinality and traffic volumes are never exposed to the public internet. For multi-worker deployments (`uvicorn --workers 2`), set `PROMETHEUS_MULTIPROC_DIR` to a writable directory cleared at container startup.
