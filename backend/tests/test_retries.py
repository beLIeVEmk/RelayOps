"""Unit and integration tests for Phase 5 retries, backoff, DLQ, and crash recovery."""

from datetime import timedelta
from typing import Any

import httpx
import pytest
from bson import ObjectId
from httpx import AsyncClient

from app.config import Settings
from app.core.constants import COLLECTION_DELIVERIES, COLLECTION_DELIVERY_ATTEMPTS
from app.database import db_manager
from app.services.delivery_service import process_delivery
from app.services.retry_service import calculate_backoff_seconds
from app.utils.datetime import utc_now
from app.workers.dispatcher import reconcile_deliveries

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
ENDPOINTS_URL = "/api/v1/endpoints"
EVENTS_URL = "/api/v1/events"
DELIVERIES_URL = "/api/v1/deliveries"


async def _setup_delivery(client: AsyncClient, *, email: str = "rahul@example.com") -> tuple[str, str]:
    await client.post(
        REGISTER_URL,
        json={"name": "Rahul", "email": email, "password": "StrongPassword123"},
    )
    login = await client.post(
        LOGIN_URL,
        json={"email": email, "password": "StrongPassword123"},
    )
    token = login.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    await client.post(
        ENDPOINTS_URL,
        headers=headers,
        json={
            "name": "Analytics Service",
            "url": "https://analytics.example.com/webhooks",
            "event_types": ["order.created"],
        },
    )
    ev = await client.post(
        EVENTS_URL,
        headers=headers,
        json={"event_type": "order.created", "payload": {"order_id": "ORD101"}},
    )
    ev_detail = await client.get(f"{EVENTS_URL}/{ev.json()['data']['event_id']}", headers=headers)
    delivery_id = ev_detail.json()["data"]["deliveries"][0]["delivery_id"]
    return token, delivery_id


async def _noop_validator(url: str, **_kwargs: Any) -> str:
    return url


def test_calculate_backoff_exponential_schedule() -> None:
    """Exponential backoff doubles delay per attempt and respects jitter bounds."""
    assert calculate_backoff_seconds(1, base_delay=5, jitter_ratio=0.0) == 5
    assert calculate_backoff_seconds(2, base_delay=5, jitter_ratio=0.0) == 10
    assert calculate_backoff_seconds(3, base_delay=5, jitter_ratio=0.0) == 20
    assert calculate_backoff_seconds(4, base_delay=5, jitter_ratio=0.0) == 40

    for _ in range(20):
        jittered = calculate_backoff_seconds(2, base_delay=5, jitter_ratio=0.2)
        assert 8 <= jittered <= 12


@pytest.mark.asyncio
async def test_exhausting_retries_moves_delivery_to_dlq_and_manual_retry_recovers(
    client: AsyncClient, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """5 failed attempts move delivery to dead (DLQ); manual retry queues attempt 6 -> success."""
    monkeypatch.setattr(test_settings, "retry_jitter_ratio", 0.0)
    token, delivery_id = await _setup_delivery(client)
    headers = {"Authorization": f"Bearer {token}"}
    db = db_manager.get_database()

    scheduled_countdowns: list[int | None] = []

    def fake_enqueue(_del_id: str, *, countdown: int | None = None) -> bool:
        scheduled_countdowns.append(countdown)
        return True

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as mock_http:
        for attempt_idx in range(1, 6):
            res = await process_delivery(
                db,
                delivery_id=delivery_id,
                settings=test_settings,
                http_client=mock_http,
                url_validator=_noop_validator,
                enqueue_fn=fake_enqueue,
            )
            assert res is not None
            assert res["attempt_count"] == attempt_idx
            if attempt_idx < 5:
                assert res["status"] == "retry_scheduled"
            else:
                assert res["status"] == "dead"
                assert res["completed_at"] is not None

    assert scheduled_countdowns == [5, 10, 20, 40]
    assert await db[COLLECTION_DELIVERY_ATTEMPTS].count_documents(
        {"delivery_id": ObjectId(delivery_id)}
    ) == 5

    # Manual retry blocked if delivery is currently processing
    await db[COLLECTION_DELIVERIES].update_one(
        {"_id": ObjectId(delivery_id)}, {"$set": {"status": "processing"}}
    )
    conflict_resp = await client.post(f"{DELIVERIES_URL}/{delivery_id}/retry", headers=headers)
    assert conflict_resp.status_code == 409
    assert conflict_resp.json()["error"]["code"] == "DELIVERY_ALREADY_PROCESSING"

    # Restore dead state and trigger manual retry
    await db[COLLECTION_DELIVERIES].update_one(
        {"_id": ObjectId(delivery_id)}, {"$set": {"status": "dead"}}
    )
    retry_resp = await client.post(f"{DELIVERIES_URL}/{delivery_id}/retry", headers=headers)
    assert retry_resp.status_code == 202
    assert retry_resp.json()["message"] == "Manual retry queued"
    assert retry_resp.json()["data"] == {"delivery_id": delivery_id, "status": "queued"}

    def ok_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="Recovered")

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as mock_http:
        recovered = await process_delivery(
            db,
            delivery_id=delivery_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_validator,
            enqueue_fn=fake_enqueue,
        )
    assert recovered is not None
    assert recovered["status"] == "success"
    assert recovered["attempt_count"] == 6

    detail = await client.get(f"{DELIVERIES_URL}/{delivery_id}", headers=headers)
    assert len(detail.json()["data"]["attempts"]) == 6
    assert detail.json()["data"]["attempts"][-1]["status"] == "success"

    # Cannot manually retry a successful delivery
    invalid_retry = await client.post(f"{DELIVERIES_URL}/{delivery_id}/retry", headers=headers)
    assert invalid_retry.status_code == 400
    assert invalid_retry.json()["error"]["code"] == "INVALID_RETRY_STATE"


@pytest.mark.asyncio
async def test_dispatcher_recovers_expired_leases_due_retries_and_orphans(
    client: AsyncClient, test_settings: Settings
) -> None:
    """reconcile_deliveries recovers crashed processing leases, due retries, and old queued rows."""
    _token, del_lease = await _setup_delivery(client, email="u1@example.com")
    _token2, del_retry = await _setup_delivery(client, email="u2@example.com")
    _token3, del_orphan = await _setup_delivery(client, email="u3@example.com")

    db = db_manager.get_database()
    now = utc_now()

    await db[COLLECTION_DELIVERIES].update_one(
        {"_id": ObjectId(del_lease)},
        {"$set": {"status": "processing", "lease_expires_at": now - timedelta(seconds=10)}},
    )
    await db[COLLECTION_DELIVERIES].update_one(
        {"_id": ObjectId(del_retry)},
        {"$set": {"status": "retry_scheduled", "next_retry_at": now - timedelta(seconds=5)}},
    )
    await db[COLLECTION_DELIVERIES].update_one(
        {"_id": ObjectId(del_orphan)},
        {"$set": {"status": "queued", "updated_at": now - timedelta(seconds=120)}},
    )

    requeued: list[str] = []
    summary = await reconcile_deliveries(
        db,
        settings=test_settings,
        enqueue_fn=lambda del_id: requeued.append(del_id) or True,
    )

    assert summary == {
        "recovered_leases": 1,
        "dispatched_retries": 1,
        "requeued_orphans": 1,
    }
    assert set(requeued) == {del_lease, del_retry, del_orphan}

    lease_doc = await db[COLLECTION_DELIVERIES].find_one({"_id": ObjectId(del_lease)})
    assert lease_doc is not None and lease_doc["status"] == "queued"
    assert lease_doc["lease_expires_at"] is None
