"""Unit and integration tests for Phase 4 Background Delivery and Delivery APIs."""

import asyncio
import hashlib
import hmac
import json
import os
from typing import Any

import httpx
import pytest
import redis as redis_sync
from bson import ObjectId
from httpx import AsyncClient

from app.config import Settings
from app.core.constants import COLLECTION_DELIVERIES, COLLECTION_DELIVERY_ATTEMPTS
from app.core.exceptions import BadRequestException
from app.database import db_manager
from app.services.delivery_service import process_delivery
from app.workers import delivery_worker

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
ENDPOINTS_URL = "/api/v1/endpoints"
EVENTS_URL = "/api/v1/events"
DELIVERIES_URL = "/api/v1/deliveries"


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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _noop_url_validator(url: str, **_kwargs: Any) -> str:
    return url


async def _setup_event_and_delivery(
    client: AsyncClient,
    *,
    email: str = "rahul@example.com",
    url: str = "https://inventory.example.com/webhooks/orders",
) -> tuple[str, str, str, str, str]:
    token = await _register_and_login(client, name="Rahul", email=email)
    ep_resp = await client.post(
        ENDPOINTS_URL,
        headers=_auth(token),
        json={
            "name": "Inventory Service",
            "url": url,
            "event_types": ["order.created"],
        },
    )
    assert ep_resp.status_code == 201
    endpoint_id = ep_resp.json()["data"]["endpoint_id"]
    signing_secret = ep_resp.json()["data"]["signing_secret"]

    ev_resp = await client.post(
        EVENTS_URL,
        headers=_auth(token),
        json={
            "event_type": "order.created",
            "payload": {"order_id": "ORD101", "amount": 2500},
        },
    )
    assert ev_resp.status_code == 202
    event_id = ev_resp.json()["data"]["event_id"]

    ev_detail = await client.get(f"{EVENTS_URL}/{event_id}", headers=_auth(token))
    delivery_id = ev_detail.json()["data"]["deliveries"][0]["delivery_id"]
    return token, endpoint_id, signing_secret, event_id, delivery_id


@pytest.mark.asyncio
async def test_process_delivery_http_200_signs_payload_and_records_attempt(
    client: AsyncClient, test_settings: Settings
) -> None:
    """Successful 200 delivery verifies HMAC signature, headers, delivery state, and attempt log."""
    token, endpoint_id, secret, event_id, delivery_id = await _setup_event_and_delivery(client)
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"received": True})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        updated = await process_delivery(
            db_manager.get_database(),
            delivery_id=delivery_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_url_validator,
        )

    assert updated is not None
    assert updated["status"] == "success"
    assert updated["attempt_count"] == 1
    assert updated["last_http_status"] == 200
    assert updated["last_error"] is None
    assert updated["lease_expires_at"] is None
    assert updated["completed_at"] is not None

    assert len(captured) == 1
    req = captured[0]
    assert str(req.url) == "https://inventory.example.com/webhooks/orders"
    assert req.headers["Content-Type"] == "application/json"
    assert req.headers["X-RelayOps-Event"] == "order.created"
    assert req.headers["X-RelayOps-Delivery"] == delivery_id

    expected_sig = (
        "sha256=" + hmac.new(secret.encode("utf-8"), req.content, hashlib.sha256).hexdigest()
    )
    assert req.headers["X-RelayOps-Signature"] == expected_sig

    body_json = json.loads(req.content.decode("utf-8"))
    assert body_json["event_id"] == event_id
    assert body_json["event_type"] == "order.created"
    assert body_json["data"] == {"order_id": "ORD101", "amount": 2500}
    assert body_json["created_at"].endswith("Z")

    detail_resp = await client.get(f"{DELIVERIES_URL}/{delivery_id}", headers=_auth(token))
    assert detail_resp.status_code == 200
    detail = detail_resp.json()["data"]
    assert detail["status"] == "success"
    assert detail["attempt_count"] == 1
    assert len(detail["attempts"]) == 1
    assert detail["attempts"][0]["http_status"] == 200
    assert detail["attempts"][0]["status"] == "success"
    assert "signing_secret" not in detail

    db = db_manager.get_database()
    indexes = await db[COLLECTION_DELIVERY_ATTEMPTS].index_information()
    assert "uniq_delivery_attempts_delivery_attempt_num" in indexes
    assert "idx_delivery_attempts_created_at" in indexes


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [302, 400, 503])
async def test_process_delivery_non_2xx_and_redirects_fail_and_record_attempt(
    client: AsyncClient, test_settings: Settings, status_code: int
) -> None:
    """HTTP 3xx (redirects disabled), 4xx, and 5xx responses record failed attempts."""
    token, _ep, _secret, _ev, delivery_id = await _setup_event_and_delivery(client)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text="Destination error")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        updated = await process_delivery(
            db_manager.get_database(),
            delivery_id=delivery_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_url_validator,
            enqueue_fn=lambda _id, **_kw: True,
        )

    assert updated is not None
    assert updated["status"] == "retry_scheduled"
    assert updated["attempt_count"] == 1
    assert updated["next_retry_at"] is not None
    assert updated["last_http_status"] == status_code
    assert updated["lease_expires_at"] is None

    detail_resp = await client.get(f"{DELIVERIES_URL}/{delivery_id}", headers=_auth(token))
    attempt = detail_resp.json()["data"]["attempts"][0]
    assert attempt["status"] == "failed"
    assert attempt["http_status"] == status_code


@pytest.mark.asyncio
async def test_process_delivery_handles_timeout_and_connection_errors(
    client: AsyncClient, test_settings: Settings
) -> None:
    """Timeouts and connection errors are caught and persisted cleanly in delivery_attempts."""
    token, _ep, _secret, _ev, delivery_id = await _setup_event_and_delivery(client)

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as mock_http:
        updated = await process_delivery(
            db_manager.get_database(),
            delivery_id=delivery_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_url_validator,
            enqueue_fn=lambda _id, **_kw: True,
        )

    assert updated is not None
    assert updated["status"] == "retry_scheduled"
    assert updated["last_http_status"] is None
    assert "timed out" in updated["last_error"]

    detail_resp = await client.get(f"{DELIVERIES_URL}/{delivery_id}", headers=_auth(token))
    attempt = detail_resp.json()["data"]["attempts"][0]
    assert attempt["status"] == "failed"
    assert attempt["http_status"] is None


@pytest.mark.asyncio
async def test_process_delivery_blocks_ssrf_rebind_at_delivery_time(
    client: AsyncClient, test_settings: Settings
) -> None:
    """SSRF failure at delivery time prevents outbound HTTP and records failure."""
    _token, _ep, _secret, _ev, delivery_id = await _setup_event_and_delivery(client)
    http_called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal http_called
        http_called = True
        return httpx.Response(200)

    async def failing_ssrf(_url: str, **_kwargs: Any) -> str:
        raise BadRequestException(
            message="Webhook URL resolves to a blocked private or internal IP address",
            code="INVALID_WEBHOOK_URL",
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        updated = await process_delivery(
            db_manager.get_database(),
            delivery_id=delivery_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=failing_ssrf,
            enqueue_fn=lambda _id, **_kw: True,
        )

    assert http_called is False
    assert updated is not None
    assert updated["status"] == "retry_scheduled"
    assert "private or internal IP" in updated["last_error"]


@pytest.mark.asyncio
async def test_concurrent_workers_only_claim_and_send_once(
    client: AsyncClient, test_settings: Settings
) -> None:
    """Concurrent workers running process_delivery on the same ID only send one HTTP call."""
    _token, _ep, _secret, _ev, delivery_id = await _setup_event_and_delivery(client)
    send_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal send_count
        send_count += 1
        return httpx.Response(200, text="ok")

    db = db_manager.get_database()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        results = await asyncio.gather(
            process_delivery(
                db,
                delivery_id=delivery_id,
                settings=test_settings,
                http_client=mock_http,
                url_validator=_noop_url_validator,
            ),
            process_delivery(
                db,
                delivery_id=delivery_id,
                settings=test_settings,
                http_client=mock_http,
                url_validator=_noop_url_validator,
            ),
        )

    assert send_count == 1
    assert sum(1 for r in results if r is not None) == 1
    assert await db[COLLECTION_DELIVERY_ATTEMPTS].count_documents(
        {"delivery_id": ObjectId(delivery_id)}
    ) == 1


@pytest.mark.asyncio
async def test_secret_rotation_grace_window_for_previously_queued_deliveries(
    client: AsyncClient, test_settings: Settings
) -> None:
    """Deliveries created before rotation sign with old secret; newer ones sign with new secret."""
    token, endpoint_id, old_secret, _ev1, pre_rotation_del_id = await _setup_event_and_delivery(
        client
    )

    rotate_resp = await client.post(
        f"{ENDPOINTS_URL}/{endpoint_id}/rotate-secret", headers=_auth(token)
    )
    assert rotate_resp.status_code == 200
    new_secret = rotate_resp.json()["data"]["signing_secret"]

    ev2 = await client.post(
        EVENTS_URL,
        headers=_auth(token),
        json={"event_type": "order.created", "payload": {"order_id": "ORD202"}},
    )
    ev2_detail = await client.get(
        f"{EVENTS_URL}/{ev2.json()['data']['event_id']}", headers=_auth(token)
    )
    post_rotation_del_id = ev2_detail.json()["data"]["deliveries"][0]["delivery_id"]

    signatures: dict[str, tuple[str, bytes]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        del_id = request.headers["X-RelayOps-Delivery"]
        signatures[del_id] = (request.headers["X-RelayOps-Signature"], request.content)
        return httpx.Response(200)

    db = db_manager.get_database()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        await process_delivery(
            db,
            delivery_id=pre_rotation_del_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_url_validator,
        )
        await process_delivery(
            db,
            delivery_id=post_rotation_del_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_url_validator,
        )

    pre_sig, pre_body = signatures[pre_rotation_del_id]
    expected_old = "sha256=" + hmac.new(old_secret.encode(), pre_body, hashlib.sha256).hexdigest()
    assert pre_sig == expected_old

    post_sig, post_body = signatures[post_rotation_del_id]
    expected_new = "sha256=" + hmac.new(new_secret.encode(), post_body, hashlib.sha256).hexdigest()
    assert post_sig == expected_new


@pytest.mark.asyncio
async def test_delivery_list_filtering_and_cross_user_isolation(
    client: AsyncClient, test_settings: Settings
) -> None:
    """GET /deliveries supports filtering/pagination and enforces user ownership."""
    token_a, endpoint_id, _secret, _ev, delivery_id = await _setup_event_and_delivery(
        client, email="usera@example.com"
    )
    token_b = await _register_and_login(client, name="User B", email="userb@example.com")

    list_resp = await client.get(
        f"{DELIVERIES_URL}?page=1&limit=10&status=queued&endpoint_id={endpoint_id}&event_type=order.created",
        headers=_auth(token_a),
    )
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["pagination"] == {"page": 1, "limit": 10, "total": 1}
    assert body["data"][0]["delivery_id"] == delivery_id
    assert body["data"][0]["status"] == "queued"

    # Cross-user isolation
    assert (await client.get(DELIVERIES_URL, headers=_auth(token_b))).json()["data"] == []
    cross_detail = await client.get(
        f"{DELIVERIES_URL}/{delivery_id}", headers=_auth(token_b)
    )
    assert cross_detail.status_code == 404
    assert cross_detail.json()["error"]["code"] == "DELIVERY_NOT_FOUND"


def test_enqueue_delivery_task_handles_broker_failure_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Broker errors during enqueue return False without raising into API handlers."""

    def failing_apply_async(**_kwargs: Any) -> None:
        raise ConnectionError("Redis unavailable")

    monkeypatch.setattr(delivery_worker.deliver_webhook_task, "apply_async", failing_apply_async)
    assert delivery_worker.enqueue_delivery_task("674fa1000000000000000001") is False


@pytest.mark.asyncio
async def test_publish_event_triggers_enqueue_for_each_delivery(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Publishing an event calls enqueue_delivery_task with every created delivery ID."""
    enqueued_ids: list[str] = []

    def fake_enqueue(delivery_id: str, *, countdown: int | None = None) -> bool:
        enqueued_ids.append(delivery_id)
        return True

    monkeypatch.setattr("app.services.event_service.enqueue_delivery_task", fake_enqueue)

    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")
    for idx in range(2):
        await client.post(
            ENDPOINTS_URL,
            headers=_auth(token),
            json={
                "name": f"Service {idx}",
                "url": f"https://svc{idx}.example.com/webhooks",
                "event_types": ["order.created"],
            },
        )

    ev_resp = await client.post(
        EVENTS_URL,
        headers=_auth(token),
        json={"event_type": "order.created", "payload": {"order_id": "ORD1"}},
    )
    assert ev_resp.status_code == 202
    assert len(enqueued_ids) == 2

    db = db_manager.get_database()
    stored_ids = {
        str(d["_id"])
        for d in await db[COLLECTION_DELIVERIES].find({}).to_list(length=None)
    }
    assert set(enqueued_ids) == stored_ids


def test_real_redis_enqueue_pushes_celery_task_to_broker() -> None:
    """When Redis is available, enqueue_delivery_task pushes a Celery JSON task onto the queue."""
    broker_url = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/1")
    r = redis_sync.Redis.from_url(broker_url, socket_connect_timeout=0.5)
    try:
        r.ping()
    except redis_sync.RedisError:
        pytest.skip("Redis broker not running in this environment")

    r.delete("celery")
    delivery_id = "674fa1000000000000000099"
    assert delivery_worker.enqueue_delivery_task(delivery_id) is True

    assert r.llen("celery") == 1
    raw_msg = r.rpop("celery")
    assert raw_msg is not None
    envelope = json.loads(raw_msg.decode("utf-8"))
    assert envelope["headers"]["task"] == "deliver_webhook"
    assert delivery_id in envelope["headers"]["argsrepr"]
    r.delete("celery")
