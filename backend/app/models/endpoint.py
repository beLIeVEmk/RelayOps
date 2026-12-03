"""Endpoint MongoDB collection indexes and data-access helpers."""

from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_ENDPOINTS, ENDPOINT_HEALTH_HEALTHY
from app.utils.datetime import utc_now


async def ensure_endpoint_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the endpoints collection."""
    collection = db[COLLECTION_ENDPOINTS]
    await collection.create_indexes(
        [
            IndexModel(
                [("user_id", ASCENDING), ("active", ASCENDING)],
                name="idx_endpoints_user_active",
            ),
            IndexModel(
                [("event_types", ASCENDING), ("active", ASCENDING)],
                name="idx_endpoints_event_types_active",
            ),
            IndexModel([("created_at", DESCENDING)], name="idx_endpoints_created_at"),
        ]
    )


async def create_endpoint(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    name: str,
    url: str,
    event_types: list[str],
    signing_secret_encrypted: str,
) -> dict[str, Any]:
    """Insert a new webhook endpoint document and return it."""
    now = utc_now()
    document: dict[str, Any] = {
        "user_id": user_id,
        "name": name,
        "url": url,
        "event_types": event_types,
        "signing_secret_encrypted": signing_secret_encrypted,
        "previous_signing_secret_encrypted": None,
        "previous_secret_expires_at": None,
        "active": True,
        "health_status": ENDPOINT_HEALTH_HEALTHY,
        "consecutive_failures": 0,
        "created_at": now,
        "updated_at": now,
    }
    result = await db[COLLECTION_ENDPOINTS].insert_one(document)
    document["_id"] = result.inserted_id
    return document


async def list_endpoints_by_user(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    skip: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    """Return paginated endpoint documents owned by a user and total count."""
    query = {"user_id": user_id}
    collection = db[COLLECTION_ENDPOINTS]
    total = await collection.count_documents(query)
    cursor = (
        collection.find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    items = await cursor.to_list(length=limit)
    return items, total


async def find_endpoint_by_id_for_user(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
) -> dict[str, Any] | None:
    """Find a single endpoint owned by the specified user."""
    if not ObjectId.is_valid(endpoint_id):
        return None
    return await db[COLLECTION_ENDPOINTS].find_one(
        {"_id": ObjectId(endpoint_id), "user_id": user_id}
    )


async def update_endpoint_for_user(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    """Partially update an endpoint owned by the specified user and return the updated doc."""
    if not ObjectId.is_valid(endpoint_id):
        return None
    payload = {**updates, "updated_at": utc_now()}
    return await db[COLLECTION_ENDPOINTS].find_one_and_update(
        {"_id": ObjectId(endpoint_id), "user_id": user_id},
        {"$set": payload},
        return_document=ReturnDocument.AFTER,
    )


async def rotate_endpoint_secret_for_user(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
    new_secret_encrypted: str,
    previous_secret_encrypted: str,
    previous_secret_expires_at: datetime,
) -> dict[str, Any] | None:
    """Persist a rotated signing secret with a grace window for the previous secret."""
    if not ObjectId.is_valid(endpoint_id):
        return None
    return await db[COLLECTION_ENDPOINTS].find_one_and_update(
        {"_id": ObjectId(endpoint_id), "user_id": user_id},
        {
            "$set": {
                "signing_secret_encrypted": new_secret_encrypted,
                "previous_signing_secret_encrypted": previous_secret_encrypted,
                "previous_secret_expires_at": previous_secret_expires_at,
                "updated_at": utc_now(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
