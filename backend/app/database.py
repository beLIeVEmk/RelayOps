"""Async MongoDB connection management using PyMongo Async."""

import logging

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings

logger = logging.getLogger("relayops.database")


class DatabaseManager:
    """Manages the lifecycle of the AsyncMongoClient and active database."""

    def __init__(self) -> None:
        self._client: AsyncMongoClient | None = None
        self._db: AsyncDatabase | None = None

    async def connect(self, settings: Settings | None = None) -> AsyncDatabase:
        """Initialize the MongoDB client, verify connectivity, and ensure indexes."""
        cfg = settings or get_settings()
        if self._client is None:
            client = AsyncMongoClient(
                cfg.mongodb_url,
                tz_aware=True,
                serverSelectionTimeoutMS=5000,
            )
            db = client[cfg.mongodb_database]
            try:
                await db.command("ping")
                self._client = client
                self._db = db
                await self.ensure_indexes()
            except Exception:
                self._client = None
                self._db = None
                await client.close()
                raise
            logger.info("Connected to MongoDB database '%s'", cfg.mongodb_database)
        assert self._db is not None
        return self._db

    async def close(self) -> None:
        """Close the MongoDB client connection."""
        if self._client is not None:
            await self._client.close()
            self._client = None
            self._db = None
            logger.info("Disconnected from MongoDB")

    def get_database(self) -> AsyncDatabase:
        """Return the connected AsyncDatabase instance."""
        if self._db is None:
            raise RuntimeError("Database connection has not been initialized")
        return self._db

    async def ping(self) -> bool:
        """Return True if MongoDB responds to ping, False otherwise."""
        if self._db is None:
            return False
        try:
            result = await self._db.command("ping")
            return bool(result.get("ok"))
        except Exception:
            return False

    async def ensure_indexes(self) -> None:
        """Create required MongoDB indexes across registered collections."""
        from app.models.delivery import ensure_delivery_indexes
        from app.models.delivery_attempt import ensure_delivery_attempt_indexes
        from app.models.endpoint import ensure_endpoint_indexes
        from app.models.event import ensure_event_indexes
        from app.models.incident import ensure_incident_indexes
        from app.models.notification import ensure_notification_indexes
        from app.models.user import ensure_user_indexes

        db = self.get_database()
        await ensure_user_indexes(db)
        await ensure_endpoint_indexes(db)
        await ensure_event_indexes(db)
        await ensure_delivery_indexes(db)
        await ensure_delivery_attempt_indexes(db)
        await ensure_incident_indexes(db)
        await ensure_notification_indexes(db)


db_manager = DatabaseManager()


async def get_db() -> AsyncDatabase:
    """FastAPI dependency returning the active AsyncDatabase."""
    return db_manager.get_database()
