"""User MongoDB collection indexes."""

from pymongo import ASCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_USERS


async def ensure_user_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the users collection."""
    await db[COLLECTION_USERS].create_indexes(
        [
            IndexModel([("email", ASCENDING)], unique=True, name="uniq_users_email"),
            IndexModel([("created_at", ASCENDING)], name="idx_users_created_at"),
        ]
    )
