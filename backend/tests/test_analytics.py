"""Tests for Phase 7 Analytics Aggregations and Rate Limiting."""

from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.database import db_manager
from app.main import create_app
from app.services.delivery_service import process_delivery

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
ENDPOINTS_URL = "/api/v1/endpoints"
EVENTS_URL = "/api/v1/events"
OVERVIEW_URL = "/api/v1/analytics/overview"
TRENDS_URL = "/api/v1/analytics/delivery-trends"


async def _noop_validator(url: str, **_kwargs: Any) -> str:
    return url


@pytest.mark.asyncio
async def test_analytics_overview_and_trends_exclude_test_events(
    client: AsyncClient, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Analytics aggregate real events/deliveries accurately and exclude test events."""
    monkeypatch.setattr(test_settings, "default_delivery_max_attempts", 1)
    await client.post(
        REGISTER_URL,
        json={"name": "Rahul", "email": "rahul@example.com", "password": "StrongPassword123"},
    )
    login = await client.post(
        LOGIN_URL,
        json={"email": "rahul@example.com", "password": "StrongPassword123"},
    )
    token = login.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ep1 = await client.post(
        ENDPOINTS_URL,
        headers=headers,
        json={
            "name": "Inventory",
            "url": "https://inventory.example.com/hook",
            "event_types": ["order.created"],
        },
    )
    ep2 = await client.post(
        ENDPOINTS_URL,
        headers=headers,
        json={
            "name": "Analytics",
            "url": "https://analytics.example.com/hook",
            "event_types": ["order.created"],
        },
    )
    ep1_id = ep1.json()["data"]["endpoint_id"]
    ep2_id = ep2.json()["data"]["endpoint_id"]

    # Send 1 real event -> 2 deliveries, plus 1 test event (must be excluded from analytics)
    ev = await client.post(
        EVENTS_URL,
        headers=headers,
        json={"event_type": "order.created", "payload": {"order_id": "ORD1"}},
    )
    ev_detail = await client.get(f"{EVENTS_URL}/{ev.json()['data']['event_id']}", headers=headers)
    deliveries = ev_detail.json()["data"]["deliveries"]
    del_by_ep = {d["endpoint_id"]: d["delivery_id"] for d in deliveries}

    await client.post(f"{ENDPOINTS_URL}/{ep1_id}/test", headers=headers)

    db = db_manager.get_database()

    def ok_or_fail(request: httpx.Request) -> httpx.Response:
        if "inventory" in str(request.url):
            return httpx.Response(200)
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_or_fail)) as mock_http:
        await process_delivery(
            db,
            delivery_id=del_by_ep[ep1_id],
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_validator,
            enqueue_fn=lambda _id, **_kw: True,
        )
        await process_delivery(
            db,
            delivery_id=del_by_ep[ep2_id],
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_validator,
            enqueue_fn=lambda _id, **_kw: True,
        )

    overview = await client.get(f"{OVERVIEW_URL}?period=24h", headers=headers)
    assert overview.status_code == 200
    data = overview.json()["data"]
    assert data["total_events"] == 1
    assert data["total_deliveries"] == 2
    assert data["successful_deliveries"] == 1
    assert data["failed_deliveries"] == 1
    assert data["pending_deliveries"] == 0
    assert data["success_rate"] == 50.0
    assert data["active_endpoints"] == 2
    assert data["average_latency_ms"] >= 0

    trends = await client.get(f"{TRENDS_URL}?period=7d&interval=1d", headers=headers)
    assert trends.status_code == 200
    trend_points = trends.json()["data"]
    assert len(trend_points) == 1
    assert trend_points[0]["successful"] == 1
    assert trend_points[0]["failed"] == 1

    bad_period = await client.get(f"{OVERVIEW_URL}?period=99d", headers=headers)
    assert bad_period.status_code == 400
    assert bad_period.json()["error"]["code"] == "INVALID_PERIOD"


@pytest.mark.asyncio
async def test_rate_limit_middleware_returns_429(test_settings: Settings) -> None:
    """Rate limiter enforces per-minute request cap with standard 429 JSON envelope."""
    limited_settings = Settings(
        app_env="development",
        mongodb_url=test_settings.mongodb_url,
        mongodb_database=test_settings.mongodb_database,
        rate_limit_enabled=True,
        rate_limit_per_minute=2,
    )
    app = create_app(limited_settings)
    await db_manager.connect(limited_settings)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as limited_client:
            r1 = await limited_client.get("/api/v1/auth/me")
            r2 = await limited_client.get("/api/v1/auth/me")
            r3 = await limited_client.get("/api/v1/auth/me")
            assert r1.status_code == 401
            assert r2.status_code == 401
            assert r3.status_code == 429
            assert r3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
            assert "Retry-After" in r3.headers
    finally:
        await db_manager.close()
