"""Tests for health-check endpoints."""

import pytest
from httpx import AsyncClient

from fastapi.testclient import TestClient

from app.config import Settings
from app.database import db_manager
from app.main import create_app


@pytest.mark.asyncio
async def test_root_health_check_success(client: AsyncClient) -> None:
    """GET /health returns 200 and connected database status."""
    response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["status"] == "healthy"
    assert body["data"]["database"] == "connected"
    assert body["data"]["timestamp"].endswith("Z")
    assert "X-Request-ID" in response.headers


@pytest.mark.asyncio
async def test_v1_health_check_success(client: AsyncClient) -> None:
    """GET /api/v1/health returns 200 and connected database status."""
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["status"] == "healthy"
    assert body["data"]["database"] == "connected"


@pytest.mark.asyncio
async def test_health_check_returns_503_when_db_unavailable(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GET /api/v1/health returns 503 with standard error envelope if DB ping fails."""

    async def fake_ping() -> bool:
        return False

    monkeypatch.setattr(db_manager, "ping", fake_ping)

    response = await client.get("/api/v1/health")

    assert response.status_code == 503
    body = response.json()
    assert body == {
        "success": False,
        "error": {
            "code": "DATABASE_UNAVAILABLE",
            "message": "Database health check failed",
        },
    }


def test_app_lifespan_connects_and_closes_db(test_settings: Settings) -> None:
    """FastAPI lifespan connects to MongoDB on startup and closes on shutdown."""
    app = create_app(test_settings)
    with TestClient(app) as sync_client:
        resp = sync_client.get("/api/v1/health")
        assert resp.status_code == 200
        assert resp.json()["data"]["database"] == "connected"
