"""Delivery MongoDB collection indexes."""

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_DELIVERIES


async def ensure_delivery_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the deliveries collection."""
    await db[COLLECTION_DELIVERIES].create_indexes(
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
