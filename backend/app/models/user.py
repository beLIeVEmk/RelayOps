"""User MongoDB collection indexes and data-access helpers."""

from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import COLLECTION_USERS, DEFAULT_NOTIFICATION_PREFERENCES
from app.utils.datetime import utc_now


async def ensure_user_indexes(db: AsyncDatabase) -> None:
    """Ensure required indexes exist on the users collection."""
    collection = db[COLLECTION_USERS]
    await collection.create_indexes(
        [
            IndexModel([("email", ASCENDING)], unique=True, name="uniq_users_email"),
            IndexModel([("created_at", ASCENDING)], name="idx_users_created_at"),
        ]
    )


async def find_user_by_email(db: AsyncDatabase, email: str) -> dict[str, Any] | None:
    """Find a user document by normalized email address."""
    return await db[COLLECTION_USERS].find_one({"email": email.strip().lower()})


async def find_user_by_id(db: AsyncDatabase, user_id: str) -> dict[str, Any] | None:
    """Find a user document by string ObjectId."""
    if not ObjectId.is_valid(user_id):
        return None
    return await db[COLLECTION_USERS].find_one({"_id": ObjectId(user_id)})


async def create_user(
    db: AsyncDatabase,
    *,
    name: str,
    email: str,
    password_hash: str,
) -> dict[str, Any]:
    """Insert a new user document and return the persisted document."""
    now = utc_now()
    document: dict[str, Any] = {
        "name": name.strip(),
        "email": email.strip().lower(),
        "password_hash": password_hash,
        "notification_preferences": dict(DEFAULT_NOTIFICATION_PREFERENCES),
        "created_at": now,
        "updated_at": now,
    }
    result = await db[COLLECTION_USERS].insert_one(document)
    document["_id"] = result.inserted_id
    return document


async def update_user_password_hash(
    db: AsyncDatabase,
    user_id: ObjectId,
    password_hash: str,
) -> None:
    """Update a user's password hash and updated_at timestamp."""
    await db[COLLECTION_USERS].update_one(
        {"_id": user_id},
        {"$set": {"password_hash": password_hash, "updated_at": utc_now()}},
    )
