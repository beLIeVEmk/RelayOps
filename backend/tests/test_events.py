"""Integration tests for Phase 3 Event Ingestion, Routing, and Test Events."""

from datetime import timedelta

import pytest
from bson import ObjectId
from httpx import AsyncClient

from app.config import Settings
from app.core.constants import COLLECTION_DELIVERIES, COLLECTION_EVENTS
from app.database import db_manager
from app.utils.datetime import format_iso_utc, utc_now

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
ENDPOINTS_URL = "/api/v1/endpoints"
EVENTS_URL = "/api/v1/events"


async def _register_and_login(
    client: AsyncClient, *, name: str, email: str, password: str = "StrongPassword123"
) -> str:
    reg = await client.post(
        REGISTER_URL,
        json={"name": name, "email": email, "password": password},
    )
    assert reg.status_code == 201
    login = await client.post(
        LOGIN_URL,
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return login.json()["data"]["access_token"]


def _auth_headers(token: str, *, idempotency_key: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


async def _create_endpoint(
    client: AsyncClient,
    token: str,
    *,
    name: str,
    url: str,
    event_types: list[str],
) -> str:
    resp = await client.post(
        ENDPOINTS_URL,
        headers=_auth_headers(token),
        json={"name": name, "url": url, "event_types": event_types},
    )
    assert resp.status_code == 201
    return resp.json()["data"]["endpoint_id"]


@pytest.mark.asyncio
async def test_publish_event_routes_only_to_matching_active_endpoints(
    client: AsyncClient,
) -> None:
    """Publishing an event creates 1 event and N queued deliveries for matching active endpoints."""
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")

    end_inventory = await _create_endpoint(
        client,
        token,
        name="Inventory Service",
        url="https://inventory.example.com/webhooks",
        event_types=["order.created", "order.cancelled"],
    )
    end_analytics = await _create_endpoint(
        client,
        token,
        name="Analytics Service",
        url="https://analytics.example.com/webhooks",
        event_types=["order.created"],
    )
    await _create_endpoint(
        client,
        token,
        name="Email Service",
        url="https://email.example.com/webhooks",
        event_types=["user.registered"],
    )
    end_inactive = await _create_endpoint(
        client,
        token,
        name="Inactive Service",
        url="https://old.example.com/webhooks",
        event_types=["order.created"],
    )
    del_resp = await client.delete(
        f"{ENDPOINTS_URL}/{end_inactive}", headers=_auth_headers(token)
    )
    assert del_resp.status_code == 200

    resp = await client.post(
        EVENTS_URL,
        headers=_auth_headers(token, idempotency_key="order-ORD101-created"),
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD101", "amount": 2500},
            "metadata": {"source": "order-service"},
        },
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["success"] is True
    assert body["message"] == "Event accepted for processing"
    data = body["data"]
    assert data["event_type"] == "order.created"
    assert data["status"] == "accepted"
    assert data["matched_endpoints"] == 2
    assert data["created_at"].endswith("Z")

    event_id = data["event_id"]
    db = db_manager.get_database()

    stored_event = await db[COLLECTION_EVENTS].find_one({"_id": ObjectId(event_id)})
    assert stored_event is not None
    assert stored_event["is_test"] is False
    assert stored_event["matched_endpoints"] == 2

    deliveries = await db[COLLECTION_DELIVERIES].find({"event_id": ObjectId(event_id)}).to_list(None)
    assert len(deliveries) == 2
    delivered_endpoint_ids = {str(d["endpoint_id"]) for d in deliveries}
    assert delivered_endpoint_ids == {end_inventory, end_analytics}
    for d in deliveries:
        assert d["status"] == "queued"
        assert d["attempt_count"] == 0
        assert d["max_attempts"] == 5
        assert d["event_type"] == "order.created"
        assert d["target_url_snapshot"].startswith("https://")

    event_indexes = await db[COLLECTION_EVENTS].index_information()
    assert "uniq_events_user_idempotency_key" in event_indexes
    assert "idx_events_user_created_at" in event_indexes
    assert "idx_events_user_type_created_at" in event_indexes

    delivery_indexes = await db[COLLECTION_DELIVERIES].index_information()
    assert "idx_deliveries_event_created_at" in delivery_indexes
    assert "idx_deliveries_user_created_at" in delivery_indexes
    assert "idx_deliveries_user_status_created_at" in delivery_indexes
    assert "idx_deliveries_endpoint_created_at" in delivery_indexes
    assert "idx_deliveries_next_retry_at" in delivery_indexes
    assert "idx_deliveries_lease_expires_at" in delivery_indexes


@pytest.mark.asyncio
async def test_unmatched_event_is_rejected_and_not_persisted(client: AsyncClient) -> None:
    """Events with no matching active endpoints return 400 and are not saved in MongoDB."""
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")
    await _create_endpoint(
        client,
        token,
        name="Inventory Service",
        url="https://inventory.example.com/webhooks",
        event_types=["order.created"],
    )

    resp = await client.post(
        EVENTS_URL,
        headers=_auth_headers(token),
        json={
            "event_type": "payment.refunded",
            "payload": {"refund_id": "REF1"},
        },
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "NO_MATCHING_ENDPOINTS"

    db = db_manager.get_database()
    assert await db[COLLECTION_EVENTS].count_documents({"event_type": "payment.refunded"}) == 0
    assert await db[COLLECTION_DELIVERIES].count_documents({"event_type": "payment.refunded"}) == 0


@pytest.mark.asyncio
async def test_list_and_get_event_details_with_filters_and_isolation(
    client: AsyncClient,
) -> None:
    """GET /events filters and paginates without payloads; GET /events/{id} includes deliveries."""
    token_a = await _register_and_login(client, name="User A", email="usera@example.com")
    token_b = await _register_and_login(client, name="User B", email="userb@example.com")

    end_a = await _create_endpoint(
        client,
        token_a,
        name="Endpoint A",
        url="https://a.example.com/webhooks",
        event_types=["order.created", "user.updated"],
    )

    pub1 = await client.post(
        EVENTS_URL,
        headers=_auth_headers(token_a),
        json={"event_type": "order.created", "payload": {"order_id": "1"}},
    )
    pub2 = await client.post(
        EVENTS_URL,
        headers=_auth_headers(token_a),
        json={"event_type": "user.updated", "payload": {"user": "u1"}},
    )
    event_a1_id = pub1.json()["data"]["event_id"]
    assert pub2.status_code == 202

    list_all = await client.get(f"{EVENTS_URL}?page=1&limit=10", headers=_auth_headers(token_a))
    assert list_all.status_code == 200
    assert list_all.json()["pagination"] == {"page": 1, "limit": 10, "total": 2}
    for item in list_all.json()["data"]:
        assert "payload" not in item

    now = utc_now()
    from_str = format_iso_utc(now - timedelta(minutes=5))
    to_str = format_iso_utc(now + timedelta(minutes=5))
    filtered = await client.get(
        f"{EVENTS_URL}?event_type=order.created&status=accepted&from={from_str}&to={to_str}",
        headers=_auth_headers(token_a),
    )
    assert filtered.status_code == 200
    assert filtered.json()["pagination"]["total"] == 1
    assert filtered.json()["data"][0]["event_id"] == event_a1_id

    bad_range = await client.get(
        f"{EVENTS_URL}?from={to_str}&to={from_str}",
        headers=_auth_headers(token_a),
    )
    assert bad_range.status_code == 400
    assert bad_range.json()["error"]["code"] == "INVALID_DATE_RANGE"

    detail = await client.get(f"{EVENTS_URL}/{event_a1_id}", headers=_auth_headers(token_a))
    assert detail.status_code == 200
    detail_data = detail.json()["data"]
    assert detail_data["event_id"] == event_a1_id
    assert detail_data["payload"] == {"order_id": "1"}
    assert len(detail_data["deliveries"]) == 1
    assert detail_data["deliveries"][0]["endpoint_id"] == end_a
    assert detail_data["deliveries"][0]["status"] == "queued"

    # Cross-user isolation: User B cannot view User A's event and User B's events don't route to A
    assert (
        await client.get(f"{EVENTS_URL}/{event_a1_id}", headers=_auth_headers(token_b))
    ).status_code == 404

    pub_b = await client.post(
        EVENTS_URL,
        headers=_auth_headers(token_b),
        json={"event_type": "order.created", "payload": {"order_id": "B1"}},
    )
    assert pub_b.status_code == 400
    assert pub_b.json()["error"]["code"] == "NO_MATCHING_ENDPOINTS"


@pytest.mark.asyncio
async def test_oversized_payload_rejected(
    client: AsyncClient, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Payloads exceeding max_event_payload_bytes return 400 PAYLOAD_TOO_LARGE."""
    monkeypatch.setattr(test_settings, "max_event_payload_bytes", 1024)
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")

    resp = await client.post(
        EVENTS_URL,
        headers=_auth_headers(token),
        json={
            "event_type": "order.created",
            "payload": {"blob": "x" * 2000},
        },
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.asyncio
async def test_send_test_event_queues_delivery_and_rejects_inactive_endpoint(
    client: AsyncClient,
) -> None:
    """POST /endpoints/{id}/test creates a test event + queued delivery; inactive endpoint fails."""
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")
    endpoint_id = await _create_endpoint(
        client,
        token,
        name="Inventory Service",
        url="https://inventory.example.com/webhooks",
        event_types=["order.created"],
    )

    test_resp = await client.post(
        f"{ENDPOINTS_URL}/{endpoint_id}/test",
        headers=_auth_headers(token),
        json={
            "event_type": "relayops.test",
            "payload": {"message": "Testing webhook integration"},
        },
    )
    assert test_resp.status_code == 202
    body = test_resp.json()
    assert body["success"] is True
    assert body["message"] == "Test delivery queued"
    data = body["data"]
    assert data["status"] == "queued"

    db = db_manager.get_database()
    stored_event = await db[COLLECTION_EVENTS].find_one({"_id": ObjectId(data["event_id"])})
    assert stored_event is not None
    assert stored_event["is_test"] is True

    stored_delivery = await db[COLLECTION_DELIVERIES].find_one(
        {"_id": ObjectId(data["delivery_id"])}
    )
    assert stored_delivery is not None
    assert stored_delivery["status"] == "queued"
    assert str(stored_delivery["endpoint_id"]) == endpoint_id

    await client.delete(f"{ENDPOINTS_URL}/{endpoint_id}", headers=_auth_headers(token))
    inactive_resp = await client.post(
        f"{ENDPOINTS_URL}/{endpoint_id}/test",
        headers=_auth_headers(token),
    )
    assert inactive_resp.status_code == 400
    assert inactive_resp.json()["error"]["code"] == "ENDPOINT_INACTIVE"
