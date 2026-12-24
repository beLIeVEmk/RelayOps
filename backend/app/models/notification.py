"""Notification logs MongoDB collection indexes."""

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_NOTIFICATION_LOGS


async def ensure_notification_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the notification_logs collection."""
    await db[COLLECTION_NOTIFICATION_LOGS].create_indexes(
        [
            IndexModel(
                [("user_id", ASCENDING), ("created_at", DESCENDING)],
                name="idx_notification_logs_user_created_at",
            ),
            IndexModel(
                [("incident_id", ASCENDING), ("type", ASCENDING)],
                unique=True,
                partialFilterExpression={"incident_id": {"$type": "objectId"}},
                name="uniq_notification_incident_type",
            ),
            IndexModel(
                [("delivery_id", ASCENDING), ("type", ASCENDING)],
                unique=True,
                partialFilterExpression={"delivery_id": {"$type": "objectId"}},
                name="uniq_notification_delivery_type",
            ),
        ]
    )
