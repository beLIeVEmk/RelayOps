"""Common Pydantic response envelopes and pagination schemas."""

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PaginationMeta(BaseModel):
    """Pagination metadata returned on list APIs."""

    page: int
    limit: int
    total: int


class ApiErrorDetail(BaseModel):
    """Structured error detail object."""

    code: str
    message: str


class ApiErrorResponse(BaseModel):
    """Standard error envelope."""

    success: bool = False
    error: ApiErrorDetail


class ApiResponse(BaseModel, Generic[T]):
    """Standard single-item or action response envelope."""

    success: bool = True
    message: str | None = None
    data: T | None = None


class PaginatedApiResponse(BaseModel, Generic[T]):
    """Standard paginated list response envelope."""

    success: bool = True
    data: list[T]
    pagination: PaginationMeta
