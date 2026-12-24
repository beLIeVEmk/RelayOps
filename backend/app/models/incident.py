"""Incident MongoDB collection indexes."""

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_INCIDENTS, INCIDENT_STATUS_OPEN


async def ensure_incident_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the incidents collection."""
    await db[COLLECTION_INCIDENTS].create_indexes(
        [
            IndexModel(
                [("endpoint_id", ASCENDING)],
                unique=True,
                partialFilterExpression={"status": INCIDENT_STATUS_OPEN},
                name="uniq_incidents_open_endpoint",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)],
                name="idx_incidents_user_status_created_at",
            ),
            IndexModel(
                [("endpoint_id", ASCENDING), ("status", ASCENDING)],
                name="idx_incidents_endpoint_status",
            ),
        ]
    )
