"""Pydantic schemas for dashboard analytics APIs."""

from pydantic import BaseModel


class AnalyticsOverviewData(BaseModel):
    """Aggregate overview metrics returned by GET /api/v1/analytics/overview."""

    total_events: int
    total_deliveries: int
    successful_deliveries: int
    failed_deliveries: int
    pending_deliveries: int
    success_rate: float
    average_latency_ms: int
    open_incidents: int
    active_endpoints: int


class DeliveryTrendPointData(BaseModel):
    """Single time-bucket point returned by GET /api/v1/analytics/delivery-trends."""

    date: str
    successful: int
    failed: int
