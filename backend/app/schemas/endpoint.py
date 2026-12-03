"""Pydantic schemas for webhook endpoint management APIs."""

from pydantic import BaseModel, Field, field_validator


def _clean_name(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Endpoint name must not be empty")
    return stripped


def _normalize_event_types(values: list[str]) -> list[str]:
    if not values:
        raise ValueError("At least one event type is required")

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = raw.strip()
        if not item:
            raise ValueError("Event type entries must not be empty")
        if any(ch.isspace() for ch in item):
            raise ValueError("Event types must not contain whitespace")
        if len(item) > 100:
            raise ValueError("Event type name must be at most 100 characters")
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
        return _clean_name(value)

    @field_validator("url")
    @classmethod
    def validate_url_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Endpoint URL must not be empty")
        return stripped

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
        return _clean_name(value) if value is not None else None

    @field_validator("url")
    @classmethod
    def validate_url_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Endpoint URL must not be empty")
        return stripped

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
