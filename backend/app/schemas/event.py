"""Pydantic schemas for event ingestion, querying, and test events."""

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.core.constants import DEFAULT_TEST_EVENT_TYPE, DELIVERY_STATUS_QUEUED, EVENT_STATUS_ACCEPTED
from app.utils.validators import normalize_event_type_name


class PublishEventRequest(BaseModel):
    """Payload for POST /api/v1/events."""

    event_type: str = Field(..., min_length=1, max_length=100)
    payload: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, value: str) -> str:
        return normalize_event_type_name(value)


class SendTestEventRequest(BaseModel):
    """Payload for POST /api/v1/endpoints/{endpoint_id}/test."""

    event_type: str = Field(default=DEFAULT_TEST_EVENT_TYPE, min_length=1, max_length=100)
    payload: dict[str, Any] = Field(
        default_factory=lambda: {"message": "Testing webhook integration"}
    )

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, value: str) -> str:
        return normalize_event_type_name(value)


class PublishEventData(BaseModel):
    """Response payload returned when an event is accepted."""

    event_id: str
    event_type: str
    status: str = EVENT_STATUS_ACCEPTED
    matched_endpoints: int
    created_at: str


class EventListItemData(BaseModel):
    """Lightweight event summary for GET /api/v1/events."""

    event_id: str
    event_type: str
    status: str = EVENT_STATUS_ACCEPTED
    matched_endpoints: int
    created_at: str


class EventDeliverySummaryData(BaseModel):
    """Summary of a delivery linked to an event."""

    delivery_id: str
    endpoint_id: str
    status: str


class EventDetailData(BaseModel):
    """Detailed event representation including payload and deliveries."""

    event_id: str
    event_type: str
    payload: dict[str, Any]
    matched_endpoints: int
    created_at: str
    deliveries: list[EventDeliverySummaryData]


class SendTestEventData(BaseModel):
    """Response payload returned when a test event delivery is queued."""

    event_id: str
    delivery_id: str
    status: str = DELIVERY_STATUS_QUEUED
