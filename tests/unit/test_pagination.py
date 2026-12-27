"""Unit tests for shared pagination primitives."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.pagination import PageParams, PaginatedResponse


@pytest.mark.parametrize(
    ("page", "page_size", "expected_offset"),
    [
        (1, 20, 0),
        (2, 20, 20),
        (3, 15, 30),
        (5, 1, 4),
    ],
)
def test_page_params_offset(page: int, page_size: int, expected_offset: int) -> None:
    """PageParams.offset computes the zero-based SQL offset."""
    params = PageParams(page=page, page_size=page_size)
    assert params.offset == expected_offset


def test_page_params_validation_bounds() -> None:
    """PageParams enforces 1-indexed pages and a max page size of 100."""
    with pytest.raises(ValidationError):
        PageParams(page=0, page_size=10)
    with pytest.raises(ValidationError):
        PageParams(page=1, page_size=0)
    with pytest.raises(ValidationError):
        PageParams(page=1, page_size=101)


@pytest.mark.parametrize(
    ("items", "total", "page", "page_size", "expected_pages", "has_next", "has_prev"),
    [
        ([], 0, 1, 10, 0, False, False),
        ([1, 2, 3], 3, 1, 10, 1, False, False),
        ([11, 12], 30, 2, 10, 3, True, True),
        ([21, 22], 22, 3, 10, 3, False, True),
        ([1, 2, 3, 4, 5], 10, 1, 5, 2, True, False),
        ([6, 7, 8, 9, 10], 10, 2, 5, 2, False, True),
    ],
)
def test_paginated_response_create(
    items: list[int],
    total: int,
    page: int,
    page_size: int,
    expected_pages: int,
    has_next: bool,
    has_prev: bool,
) -> None:
    """PaginatedResponse.create derives pages, has_next, and has_prev accurately."""
    response = PaginatedResponse.create(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )
    assert response.items == items
    assert response.total == total
    assert response.page == page
    assert response.page_size == page_size
    assert response.pages == expected_pages
    assert response.has_next is has_next
    assert response.has_prev is has_prev
