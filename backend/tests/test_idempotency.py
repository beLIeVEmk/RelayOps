"""Unit and integration tests for Phase 3 event idempotency."""

import pytest
from httpx import AsyncClient

from app.core.constants import COLLECTION_DELIVERIES, COLLECTION_EVENTS
from app.database import db_manager
from app.services.event_service import compute_request_hash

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


def test_compute_request_hash_is_deterministic_across_key_order() -> None:
    """SHA-256 request hash is invariant to JSON dictionary key ordering."""
    h1 = compute_request_hash(
        event_type="order.created",
        payload={"a": 1, "b": {"x": 10, "y": 20}},
        metadata={"source": "orders", "env": "prod"},
    )
    h2 = compute_request_hash(
        event_type="order.created",
        payload={"b": {"y": 20, "x": 10}, "a": 1},
        metadata={"env": "prod", "source": "orders"},
    )
    h3 = compute_request_hash(
        event_type="order.created",
        payload={"a": 2, "b": {"x": 10, "y": 20}},
        metadata={"source": "orders", "env": "prod"},
    )
    assert h1 == h2
    assert h1 != h3


@pytest.mark.asyncio
async def test_duplicate_idempotency_key_returns_existing_event_without_duplicates(
    client: AsyncClient,
) -> None:
    """Replaying the same Idempotency-Key and payload returns the existing event and 1 delivery."""
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")
    await client.post(
        ENDPOINTS_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Inventory",
            "url": "https://inventory.example.com/webhooks",
            "event_types": ["order.created"],
        },
    )

    body = {
        "event_type": "order.created",
        "payload": {"order_id": "ORD101", "amount": 2500},
        "metadata": {"source": "order-service"},
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "Idempotency-Key": "order-ORD101-created",
    }

    first = await client.post(EVENTS_URL, headers=headers, json=body)
    second = await client.post(EVENTS_URL, headers=headers, json=body)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["data"]["event_id"] == second.json()["data"]["event_id"]

    db = db_manager.get_database()
    assert await db[COLLECTION_EVENTS].count_documents({}) == 1
    assert await db[COLLECTION_DELIVERIES].count_documents({}) == 1


@pytest.mark.asyncio
async def test_conflicting_idempotency_key_returns_409(client: AsyncClient) -> None:
    """Reusing an Idempotency-Key with a different payload returns 409 IDEMPOTENCY_CONFLICT."""
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")
    await client.post(
        ENDPOINTS_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Inventory Service",
            "url": "https://inventory.example.com/webhooks",
            "event_types": ["order.created"],
        },
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Idempotency-Key": "order-ORD101-created",
    }

    first = await client.post(
        EVENTS_URL,
        headers=headers,
        json={"event_type": "order.created", "payload": {"order_id": "ORD101", "amount": 2500}},
    )
    assert first.status_code == 202

    conflict = await client.post(
        EVENTS_URL,
        headers=headers,
        json={"event_type": "order.created", "payload": {"order_id": "ORD999", "amount": 5000}},
    )
    assert conflict.status_code == 409
    assert conflict.json()["success"] is False
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


@pytest.mark.asyncio
async def test_idempotency_key_is_scoped_per_user_and_optional(client: AsyncClient) -> None:
    """Different users can use the same key, and omitting the key allows multiple events."""
    token_a = await _register_and_login(client, name="User A", email="usera@example.com")
    token_b = await _register_and_login(client, name="User B", email="userb@example.com")
    for token, url in (
        (token_a, "https://a.example.com/webhooks"),
        (token_b, "https://b.example.com/webhooks"),
    ):
        await client.post(
            ENDPOINTS_URL,
            headers={"Authorization": f"Bearer {token}"},
            json={"name": "Orders", "url": url, "event_types": ["order.created"]},
        )

    payload = {"event_type": "order.created", "payload": {"order_id": "ORD1"}}
    resp_a = await client.post(
        EVENTS_URL,
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "shared-key-1"},
        json=payload,
    )
    resp_b = await client.post(
        EVENTS_URL,
        headers={"Authorization": f"Bearer {token_b}", "Idempotency-Key": "shared-key-1"},
        json=payload,
    )
    assert resp_a.status_code == 202
    assert resp_b.status_code == 202
    assert resp_a.json()["data"]["event_id"] != resp_b.json()["data"]["event_id"]

    # Multiple events without Idempotency-Key must not collide on the unique partial index
    no_key_1 = await client.post(
        EVENTS_URL,
        headers={"Authorization": f"Bearer {token_a}"},
        json=payload,
    )
    no_key_2 = await client.post(
        EVENTS_URL,
        headers={"Authorization": f"Bearer {token_a}"},
        json=payload,
    )
    assert no_key_1.status_code == 202
    assert no_key_2.status_code == 202
    assert no_key_1.json()["data"]["event_id"] != no_key_2.json()["data"]["event_id"]

    too_long = await client.post(
        EVENTS_URL,
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "k" * 256},
        json=payload,
    )
    assert too_long.status_code == 400
    assert too_long.json()["error"]["code"] == "INVALID_IDEMPOTENCY_KEY"
