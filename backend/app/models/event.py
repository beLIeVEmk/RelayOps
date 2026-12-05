"""Event MongoDB collection indexes and data-access helpers."""

from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_EVENTS
from app.utils.datetime import utc_now


async def ensure_event_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the events collection."""
    collection = db[COLLECTION_EVENTS]
    await collection.create_indexes(
        [
            IndexModel(
                [("user_id", ASCENDING), ("idempotency_key", ASCENDING)],
                unique=True,
                partialFilterExpression={"idempotency_key": {"$type": "string"}},
                name="uniq_events_user_idempotency_key",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("created_at", DESCENDING), ("_id", DESCENDING)],
                name="idx_events_user_created_at",
            ),
            IndexModel(
                [
                    ("user_id", ASCENDING),
                    ("event_type", ASCENDING),
                    ("created_at", DESCENDING),
                    ("_id", DESCENDING),
                ],
                name="idx_events_user_type_created_at",
            ),
        ]
    )


async def find_event_by_idempotency_key(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    idempotency_key: str,
) -> dict[str, Any] | None:
    """Look up an existing event for a user by its idempotency key."""
    return await db[COLLECTION_EVENTS].find_one(
        {"user_id": user_id, "idempotency_key": idempotency_key}
    )


async def create_event(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    event_type: str,
    payload: dict[str, Any],
    metadata: dict[str, Any],
    idempotency_key: str | None,
    request_hash: str,
    is_test: bool,
    matched_endpoints: int,
) -> dict[str, Any]:
    """Insert a new event document into MongoDB and return it."""
    now = utc_now()
    document: dict[str, Any] = {
        "user_id": user_id,
        "event_type": event_type,
        "payload": payload,
        "metadata": metadata,
        "idempotency_key": idempotency_key,
        "request_hash": request_hash,
        "is_test": is_test,
        "matched_endpoints": matched_endpoints,
        "created_at": now,
    }
    result = await db[COLLECTION_EVENTS].insert_one(document)
    document["_id"] = result.inserted_id
    return document


async def find_event_by_id_for_user(
    db: AsyncDatabase,
    *,
    event_id: str,
    user_id: ObjectId,
) -> dict[str, Any] | None:
    """Fetch a single event owned by the authenticated user."""
    if not ObjectId.is_valid(event_id):
        return None
    return await db[COLLECTION_EVENTS].find_one(
        {"_id": ObjectId(event_id), "user_id": user_id}
    )


async def list_events_by_user(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    skip: int,
    limit: int,
    event_type: str | None = None,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """List paginated events for a user with optional event_type and date filters."""
    query: dict[str, Any] = {"user_id": user_id}
    if event_type:
        query["event_type"] = event_type
    if from_dt is not None or to_dt is not None:
        created_filter: dict[str, datetime] = {}
        if from_dt is not None:
            created_filter["$gte"] = from_dt
        if to_dt is not None:
            created_filter["$lte"] = to_dt
        query["created_at"] = created_filter

    collection = db[COLLECTION_EVENTS]
    total = await collection.count_documents(query)
    projection = {"payload": 0, "metadata": 0, "request_hash": 0}
    cursor = (
        collection.find(query, projection)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    items = await cursor.to_list(length=limit)
    return items, total
