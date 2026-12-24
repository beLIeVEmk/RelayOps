"""Event routing service: matches active endpoints and creates queued delivery records."""

from typing import Any

from bson import ObjectId
from pymongo import ASCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import (
    COLLECTION_DELIVERIES,
    COLLECTION_ENDPOINTS,
    DELIVERY_STATUS_QUEUED,
)
from app.utils.datetime import utc_now


async def route_event_to_deliveries(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    event_type: str,
) -> list[dict[str, Any]]:
    """Return active endpoints owned by user_id subscribed to event_type."""
    return await (
        db[COLLECTION_ENDPOINTS]
        .find({"user_id": user_id, "active": True, "event_types": event_type})
        .sort([("created_at", ASCENDING), ("_id", ASCENDING)])
        .to_list(length=None)
    )


async def create_queued_deliveries(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    event_id: ObjectId,
    event_type: str,
    endpoints: list[dict[str, Any]],
    max_attempts: int,
    is_test: bool = False,
) -> list[dict[str, Any]]:
    """Persist one durable queued delivery record per target endpoint."""
    if not endpoints:
        return []

    now = utc_now()
    documents = [
        {
            "user_id": user_id,
            "event_id": event_id,
            "endpoint_id": ep["_id"],
            "target_url_snapshot": ep["url"],
            "event_type": event_type,
            "is_test": is_test,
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
        for ep in endpoints
    ]
    result = await db[COLLECTION_DELIVERIES].insert_many(documents)
    for doc, inserted_id in zip(documents, result.inserted_ids):
        doc["_id"] = inserted_id
    return documents
