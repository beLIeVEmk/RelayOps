"""Event routing service for matching active endpoints and creating queued deliveries."""

from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import DELIVERY_STATUS_QUEUED
from app.models.delivery import create_deliveries_bulk, create_delivery
from app.models.endpoint import find_matching_active_endpoints
from app.utils.datetime import utc_now


async def find_subscribed_endpoints(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    event_type: str,
) -> list[dict[str, Any]]:
    """Find all active endpoints belonging to user_id subscribed to event_type."""
    return await find_matching_active_endpoints(
        db,
        user_id=user_id,
        event_type=event_type,
    )


def build_delivery_document(
    *,
    user_id: ObjectId,
    event_id: ObjectId,
    endpoint: dict[str, Any],
    event_type: str,
    max_attempts: int,
) -> dict[str, Any]:
    """Construct a durable queued delivery document for a single endpoint."""
    now = utc_now()
    return {
        "user_id": user_id,
        "event_id": event_id,
        "endpoint_id": endpoint["_id"],
        "target_url_snapshot": endpoint["url"],
        "event_type": event_type,
        "status": DELIVERY_STATUS_QUEUED,
        "attempt_count": 0,
        "max_attempts": max_attempts,
        "next_retry_at": None,
        "lease_expires_at": None,
        "last_http_status": None,
        "last_error": None,
        "last_latency_ms": None,
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }


async def create_deliveries_for_event(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    event_id: ObjectId,
    event_type: str,
    endpoints: list[dict[str, Any]],
    max_attempts: int,
) -> list[dict[str, Any]]:
    """Persist one queued delivery record per matched endpoint."""
    if not endpoints:
        return []
    docs = [
        build_delivery_document(
            user_id=user_id,
            event_id=event_id,
            endpoint=endpoint,
            event_type=event_type,
            max_attempts=max_attempts,
        )
        for endpoint in endpoints
    ]
    return await create_deliveries_bulk(db, docs)


async def create_test_delivery(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    event_id: ObjectId,
    event_type: str,
    endpoint: dict[str, Any],
    max_attempts: int,
) -> dict[str, Any]:
    """Persist a single queued delivery record for an endpoint test event."""
    doc = build_delivery_document(
        user_id=user_id,
        event_id=event_id,
        endpoint=endpoint,
        event_type=event_type,
        max_attempts=max_attempts,
    )
    return await create_delivery(db, doc)
