"""Pydantic schemas for incident management APIs."""


from pydantic import BaseModel


class IncidentListItemData(BaseModel):
    """Summary item returned by GET /api/v1/incidents."""

    incident_id: str
    endpoint_id: str
    endpoint_name: str
    title: str
    status: str
    failure_count: int
    created_at: str


class IncidentDetailData(BaseModel):
    """Detailed incident representation returned by GET /api/v1/incidents/{incident_id}."""

    incident_id: str
    endpoint_id: str
    title: str
    status: str
    failure_count: int
    last_error: str | None = None
    created_at: str
    resolved_at: str | None = None


class ResolveIncidentData(BaseModel):
    """Response payload returned when resolving an incident."""

    incident_id: str
    status: str
    resolved_at: str
