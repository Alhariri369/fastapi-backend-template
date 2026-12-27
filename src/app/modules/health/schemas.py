"""Pydantic schemas for health check responses."""

from pydantic import BaseModel, Field


class HealthStatus(BaseModel):
    """Response payload for the liveness probe."""

    status: str = Field(default="ok", examples=["ok"])


class ReadinessStatus(BaseModel):
    """Response payload for the readiness probe."""

    status: str = Field(default="ready", examples=["ready"])
    database: str = Field(default="ok", examples=["ok"])
