"""Delivery MongoDB collection indexes and data-access helpers."""

from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_DELIVERIES


async def ensure_delivery_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the deliveries collection."""
    collection = db[COLLECTION_DELIVERIES]
    await collection.create_indexes(
        [
            IndexModel(
                [("event_id", ASCENDING), ("created_at", ASCENDING), ("_id", ASCENDING)],
                name="idx_deliveries_event_created_at",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("created_at", DESCENDING), ("_id", DESCENDING)],
                name="idx_deliveries_user_created_at",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)],
                name="idx_deliveries_user_status_created_at",
            ),
            IndexModel(
                [("endpoint_id", ASCENDING), ("created_at", DESCENDING)],
                name="idx_deliveries_endpoint_created_at",
            ),
            IndexModel([("next_retry_at", ASCENDING)], name="idx_deliveries_next_retry_at"),
            IndexModel([("lease_expires_at", ASCENDING)], name="idx_deliveries_lease_expires_at"),
        ]
    )


async def create_deliveries_bulk(
    db: AsyncDatabase,
    documents: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Insert multiple delivery documents and attach their generated ObjectIds."""
    if not documents:
        return []
    result = await db[COLLECTION_DELIVERIES].insert_many(documents)
    for doc, inserted_id in zip(documents, result.inserted_ids):
        doc["_id"] = inserted_id
    return documents


async def create_delivery(
    db: AsyncDatabase,
    document: dict[str, Any],
) -> dict[str, Any]:
    """Insert a single delivery document and return it."""
    result = await db[COLLECTION_DELIVERIES].insert_one(document)
    document["_id"] = result.inserted_id
    return document


async def list_deliveries_by_event_for_user(
    db: AsyncDatabase,
    *,
    event_id: ObjectId,
    user_id: ObjectId,
) -> list[dict[str, Any]]:
    """Fetch delivery summaries belonging to an event owned by the user."""
    cursor = (
        db[COLLECTION_DELIVERIES]
        .find(
            {"event_id": event_id, "user_id": user_id},
            {"_id": 1, "endpoint_id": 1, "status": 1},
        )
        .sort([("created_at", ASCENDING), ("_id", ASCENDING)])
    )
    return await cursor.to_list(length=None)
