"""Pydantic schemas for webhook endpoint management APIs."""

from pydantic import BaseModel, Field, field_validator

from app.utils.helpers import clean_required_text, normalize_event_type


def _normalize_event_types(values: list[str]) -> list[str]:
    if not values:
        raise ValueError("At least one event type is required")

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = normalize_event_type(raw)
        if item not in seen:
            seen.add(item)
            normalized.append(item)
    return normalized


class CreateEndpointRequest(BaseModel):
    """Payload for POST /api/v1/endpoints."""

    name: str = Field(..., min_length=1, max_length=100)
    url: str = Field(..., min_length=1, max_length=2048)
    event_types: list[str] = Field(..., min_length=1)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return clean_required_text(value, "Endpoint name")

    @field_validator("url")
    @classmethod
    def validate_url_not_blank(cls, value: str) -> str:
        return clean_required_text(value, "Endpoint URL")

    @field_validator("event_types")
    @classmethod
    def validate_event_types(cls, value: list[str]) -> list[str]:
        return _normalize_event_types(value)


class UpdateEndpointRequest(BaseModel):
    """Payload for PATCH /api/v1/endpoints/{endpoint_id}."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    url: str | None = Field(default=None, min_length=1, max_length=2048)
    event_types: list[str] | None = Field(default=None, min_length=1)
    active: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        return clean_required_text(value, "Endpoint name") if value is not None else None

    @field_validator("url")
    @classmethod
    def validate_url_not_blank(cls, value: str | None) -> str | None:
        return clean_required_text(value, "Endpoint URL") if value is not None else None

    @field_validator("event_types")
    @classmethod
    def validate_event_types(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_event_types(value) if value is not None else None


class EndpointCreatedData(BaseModel):
    """Endpoint representation returned once upon creation (includes signing secret)."""

    endpoint_id: str
    name: str
    url: str
    event_types: list[str]
    active: bool
    signing_secret: str
    created_at: str


class EndpointSummaryData(BaseModel):
    """Public endpoint representation without any signing secret."""

    endpoint_id: str
    name: str
    url: str
    event_types: list[str]
    active: bool
    health_status: str
    created_at: str


class EndpointUpdatedData(BaseModel):
    """Endpoint representation returned after a PATCH update."""

    endpoint_id: str
    name: str
    url: str
    event_types: list[str]
    active: bool


class RotateSecretData(BaseModel):
    """One-time response returned when rotating an endpoint's signing secret."""

    endpoint_id: str
    signing_secret: str
