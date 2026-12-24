"""Event MongoDB collection indexes."""

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_EVENTS


async def ensure_event_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the events collection."""
    await db[COLLECTION_EVENTS].create_indexes(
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
