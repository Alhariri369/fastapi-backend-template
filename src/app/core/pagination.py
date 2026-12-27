"""Shared pagination and sorting primitives for list endpoints."""

from __future__ import annotations

import math
from typing import Generic, Literal, TypeVar

from fastapi import Query
from pydantic import BaseModel, Field

SortOrder = Literal["asc", "desc"]

T = TypeVar("T")


class PageParams(BaseModel):
    """Validated offset-pagination query parameters."""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @property
    def offset(self) -> int:
        """Return the zero-based SQL row offset for the current page."""
        return (self.page - 1) * self.page_size


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated response envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int
    has_next: bool
    has_prev: bool

    @classmethod
    def create(
        cls,
        items: list[T],
        total: int,
        page: int,
        page_size: int,
    ) -> PaginatedResponse[T]:
        """Build a paginated response with computed page metadata."""
        pages = math.ceil(total / page_size) if total > 0 else 0
        return cls(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            pages=pages,
            has_next=page < pages,
            has_prev=page > 1 and pages > 0,
        )


def get_page_params(
    page: int = Query(default=1, ge=1, description="Page number (1-indexed)."),
    page_size: int = Query(default=20, ge=1, le=100, description="Number of items per page."),
) -> PageParams:
    """FastAPI dependency returning validated pagination parameters."""
    return PageParams(page=page, page_size=page_size)
