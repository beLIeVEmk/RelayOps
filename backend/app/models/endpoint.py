"""Endpoint MongoDB collection indexes."""

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_ENDPOINTS


async def ensure_endpoint_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the endpoints collection."""
    collection = db[COLLECTION_ENDPOINTS]
    existing = await collection.index_information()
    for obsolete in (
        "idx_endpoints_event_types_active",
        "idx_endpoints_user_active",
        "idx_endpoints_created_at",
    ):
        if obsolete in existing:
            await collection.drop_index(obsolete)

    await collection.create_indexes(
        [
            IndexModel(
                [("user_id", ASCENDING), ("active", ASCENDING), ("event_types", ASCENDING)],
                name="idx_endpoints_user_active_event_types",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("created_at", DESCENDING), ("_id", DESCENDING)],
                name="idx_endpoints_user_created_at",
            ),
        ]
    )
