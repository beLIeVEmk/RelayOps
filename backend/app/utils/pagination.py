"""Pagination query parsing and metadata helpers."""

from fastapi import Query

from app.core.constants import DEFAULT_LIMIT, DEFAULT_PAGE, MAX_LIMIT


class PaginationParams:
    """Validated pagination parameters for list APIs."""

    def __init__(
        self,
        page: int = Query(default=DEFAULT_PAGE, ge=1, description="1-based page number"),
        limit: int = Query(
            default=DEFAULT_LIMIT,
            ge=1,
            le=MAX_LIMIT,
            description="Maximum items per page",
        ),
    ) -> None:
        self.page = page
        self.limit = limit

    @property
    def skip(self) -> int:
        """Return the MongoDB cursor skip offset."""
        return (self.page - 1) * self.limit


def build_pagination(page: int, limit: int, total: int) -> dict[str, int]:
    """Build standard pagination metadata dictionary."""
    return {
        "page": page,
        "limit": limit,
        "total": total,
    }
