"""FastAPI application factory and ASGI entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from scalar_fastapi import get_scalar_api_reference

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.email import EmailService, create_email_service
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestIDMiddleware, SecurityHeadersMiddleware
from app.db.session import create_engine_from_url, create_session_factory
from app.modules.health.router import router as health_router

logger = structlog.get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    email_service: EmailService | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application instance.

    Accepting optional ``settings`` and ``email_service`` overrides keeps the
    application factory easy to test in isolation without mutating globals.
    """
    resolved_settings = settings if settings is not None else get_settings()
    resolved_email_service = (
        email_service if email_service is not None else create_email_service(resolved_settings)
    )

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        configure_logging(resolved_settings)
        engine = create_engine_from_url(
            resolved_settings.DATABASE_URL,
            echo=resolved_settings.DB_ECHO,
            pool_size=resolved_settings.DB_POOL_SIZE,
            max_overflow=resolved_settings.DB_MAX_OVERFLOW,
        )
        session_factory = create_session_factory(engine)

        fastapi_app.state.settings = resolved_settings
        fastapi_app.state.email_service = resolved_email_service
        fastapi_app.state.engine = engine
        fastapi_app.state.session_factory = session_factory

        logger.info(
            "application_started",
            app_name=resolved_settings.APP_NAME,
            version=resolved_settings.APP_VERSION,
            environment=resolved_settings.ENVIRONMENT,
        )
        try:
            yield
        finally:
            await engine.dispose()
            logger.info("application_stopped")

    fastapi_app = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.APP_VERSION,
        description=resolved_settings.APP_DESCRIPTION,
        debug=resolved_settings.DEBUG,
        docs_url="/docs" if resolved_settings.DOCS_ENABLED else None,
        redoc_url="/redoc" if resolved_settings.DOCS_ENABLED else None,
        openapi_url="/openapi.json" if resolved_settings.DOCS_ENABLED else None,
        lifespan=lifespan,
    )

    # Seed settings and email service early for tools inspecting app.state.
    fastapi_app.state.settings = resolved_settings
    fastapi_app.state.email_service = resolved_email_service

    # Starlette wraps middleware in LIFO order: the last middleware added runs
    # outermost, so RequestIDMiddleware wraps SecurityHeaders, CORS, and routes.
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    fastapi_app.add_middleware(SecurityHeadersMiddleware)
    fastapi_app.add_middleware(
        RequestIDMiddleware,
        slow_request_threshold_ms=resolved_settings.SLOW_REQUEST_THRESHOLD_MS,
    )

    register_exception_handlers(fastapi_app)

    fastapi_app.include_router(health_router)
    fastapi_app.include_router(api_v1_router, prefix=resolved_settings.API_V1_PREFIX)

    if resolved_settings.DOCS_ENABLED:

        @fastapi_app.get("/scalar", include_in_schema=False)
        async def scalar_api_reference() -> HTMLResponse:
            """Serve interactive Scalar API documentation."""
            return get_scalar_api_reference(
                openapi_url=fastapi_app.openapi_url or "/openapi.json",
                title=f"{resolved_settings.APP_NAME} - Scalar",
            )

    return fastapi_app


app = create_app()
