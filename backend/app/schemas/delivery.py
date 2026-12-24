"""Pydantic schemas for delivery tracking and attempt history APIs."""

from pydantic import BaseModel


class DeliveryListItemData(BaseModel):
    """Summary item returned by GET /api/v1/deliveries."""

    delivery_id: str
    event_id: str
    endpoint_id: str
    event_type: str
    status: str
    attempt_count: int
    next_retry_at: str | None = None
    created_at: str


class DeliveryAttemptData(BaseModel):
    """Individual HTTP delivery attempt record."""

    attempt_number: int
    status: str
    http_status: int | None = None
    error: str | None = None
    duration_ms: int
    created_at: str


class DeliveryDetailData(BaseModel):
    """Detailed delivery representation including attempt history."""

    delivery_id: str
    event_id: str
    endpoint_id: str
    status: str
    attempt_count: int
    attempts: list[DeliveryAttemptData]
    next_retry_at: str | None = None


class ManualRetryData(BaseModel):
    """Response payload returned when queuing a manual delivery retry."""

    delivery_id: str
    status: str
