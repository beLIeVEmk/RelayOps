"""Delivery attempts MongoDB collection indexes."""

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_DELIVERY_ATTEMPTS


async def ensure_delivery_attempt_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the delivery_attempts collection."""
    await db[COLLECTION_DELIVERY_ATTEMPTS].create_indexes(
        [
            IndexModel(
                [("delivery_id", ASCENDING), ("attempt_number", ASCENDING)],
                unique=True,
                name="uniq_delivery_attempts_delivery_attempt_num",
            ),
            IndexModel(
                [("created_at", DESCENDING)],
                name="idx_delivery_attempts_created_at",
            ),
        ]
    )
