"""Shared pytest fixtures for RelayOps backend tests."""

import os
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("MONGODB_URL", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DATABASE", "relayops_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-chars")
os.environ.setdefault("APP_SECRET_KEY", "test-app-secret-key")
os.environ.setdefault("ENCRYPTION_KEY", "test-encryption-key")

from app.config import Settings
from app.database import db_manager
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test settings pointing at the test database."""
    return Settings(
        app_env="test",
        mongodb_url=os.environ["MONGODB_URL"],
        mongodb_database=os.environ["MONGODB_DATABASE"],
        jwt_secret_key=os.environ["JWT_SECRET_KEY"],
        jwt_expire_minutes=60,
        app_secret_key=os.environ["APP_SECRET_KEY"],
        encryption_key=os.environ["ENCRYPTION_KEY"],
    )


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Provide an HTTPX AsyncClient wired to the FastAPI app with clean DB state."""
    db = await db_manager.connect(test_settings)
    for collection_name in await db.list_collection_names():
        await db[collection_name].delete_many({})

    app = create_app(test_settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client

    for collection_name in await db.list_collection_names():
        await db[collection_name].delete_many({})
    await db_manager.close()
