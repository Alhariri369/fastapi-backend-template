"""Health check router for container orchestrators and uptime monitors."""

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ServiceUnavailableError
from app.db.session import get_db
from app.modules.health.schemas import HealthStatus, ReadinessStatus

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "/live",
    response_model=HealthStatus,
    summary="Liveness probe",
    description="Returns 200 OK when the API process is running and accepting traffic.",
)
async def liveness_check() -> HealthStatus:
    """Confirm the application process is alive without hitting external systems."""
    return HealthStatus(status="ok")


@router.get(
    "/ready",
    response_model=ReadinessStatus,
    summary="Readiness probe",
    description="Verifies database connectivity by executing a lightweight SELECT 1 query.",
)
async def readiness_check(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReadinessStatus:
    """Confirm the service and its database connection are ready to serve requests."""
    try:
        await db.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("readiness_check_failed", error=str(exc))
        raise ServiceUnavailableError(detail="Database connectivity check failed.") from exc

    return ReadinessStatus(status="ready", database="ok")
