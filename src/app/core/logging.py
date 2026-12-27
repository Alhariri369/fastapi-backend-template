"""Structured logging configuration using `structlog` and stdlib integration."""

from __future__ import annotations

import logging
import sys

import structlog

from app.core.config import Settings


def _resolve_log_level(level_name: str) -> int:
    mapping = logging.getLevelNamesMapping()
    return mapping.get(level_name.upper(), logging.INFO)


def _should_use_json(settings: Settings) -> bool:
    if settings.LOG_FORMAT == "json":
        return True
    if settings.LOG_FORMAT == "console":
        return False
    return settings.ENVIRONMENT not in ("development", "test")


def configure_logging(settings: Settings) -> None:
    """Configure structlog and root stdlib logging for console or JSON output."""
    log_level = _resolve_log_level(settings.LOG_LEVEL)
    use_json = _should_use_json(settings)

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    foreign_pre_chain: list[structlog.types.Processor]
    if use_json:
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
        foreign_pre_chain = [*shared_processors, structlog.processors.format_exc_info]
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())
        foreign_pre_chain = list(shared_processors)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=foreign_pre_chain,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)

    # RequestIDMiddleware emits structured access logs; suppress duplicate uvicorn lines.
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.handlers.clear()
    uvicorn_access.setLevel(logging.WARNING)
    uvicorn_access.propagate = True

    uvicorn_error = logging.getLogger("uvicorn.error")
    uvicorn_error.handlers.clear()
    uvicorn_error.propagate = True
