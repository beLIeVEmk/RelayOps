"""Tests for Phase 6 Incident Management, Email Notifications, and Notification Settings."""

from typing import Any

import httpx
import pytest
from bson import ObjectId
from httpx import AsyncClient

from app.config import Settings
from app.core.constants import (
    COLLECTION_ENDPOINTS,
    COLLECTION_INCIDENTS,
    COLLECTION_NOTIFICATION_LOGS,
    NOTIFICATION_TYPE_DLQ,
    NOTIFICATION_TYPE_FAILURE,
    NOTIFICATION_TYPE_RECOVERY,
)
from app.database import db_manager
from app.services.delivery_service import process_delivery
from app.services.email_service import process_notification

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
ENDPOINTS_URL = "/api/v1/endpoints"
EVENTS_URL = "/api/v1/events"
INCIDENTS_URL = "/api/v1/incidents"
SETTINGS_URL = "/api/v1/settings/notifications"


async def _register_login_and_create_endpoint(
    client: AsyncClient, *, email: str = "rahul@example.com"
) -> tuple[str, str]:
    await client.post(
        REGISTER_URL,
        json={"name": "Rahul", "email": email, "password": "StrongPassword123"},
    )
    login = await client.post(
        LOGIN_URL,
        json={"email": email, "password": "StrongPassword123"},
    )
    token = login.json()["data"]["access_token"]
    ep = await client.post(
        ENDPOINTS_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Analytics Service",
            "url": "https://analytics.example.com/webhooks",
            "event_types": ["order.created"],
        },
    )
    return token, ep.json()["data"]["endpoint_id"]


async def _publish_and_get_delivery_id(client: AsyncClient, token: str) -> str:
    headers = {"Authorization": f"Bearer {token}"}
    ev = await client.post(
        EVENTS_URL,
        headers=headers,
        json={"event_type": "order.created", "payload": {"order_id": "ORD1"}},
    )
    detail = await client.get(f"{EVENTS_URL}/{ev.json()['data']['event_id']}", headers=headers)
    return detail.json()["data"]["deliveries"][0]["delivery_id"]


async def _noop_validator(url: str, **_kwargs: Any) -> str:
    return url


@pytest.mark.asyncio
async def test_incident_lifecycle_dlq_alerts_and_auto_recovery(
    client: AsyncClient, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """5 consecutive failures open 1 incident + alerts; subsequent 200 auto-resolves & emails."""
    monkeypatch.setattr(test_settings, "retry_jitter_ratio", 0.0)
    token, endpoint_id = await _register_login_and_create_endpoint(client)
    headers = {"Authorization": f"Bearer {token}"}
    db = db_manager.get_database()

    delivery_id = await _publish_and_get_delivery_id(client, token)

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as mock_http:
        for _ in range(5):
            await process_delivery(
                db,
                delivery_id=delivery_id,
                settings=test_settings,
                http_client=mock_http,
                url_validator=_noop_validator,
                enqueue_fn=lambda _id, **_kw: True,
            )

    ep_doc = await db[COLLECTION_ENDPOINTS].find_one({"_id": ObjectId(endpoint_id)})
    assert ep_doc is not None
    assert ep_doc["consecutive_failures"] == 5
    assert ep_doc["health_status"] == "unhealthy"

    # Only 1 open incident exists and failure_alert + dlq_alert logs were created
    assert await db[COLLECTION_INCIDENTS].count_documents({"status": "open"}) == 1
    assert (
        await db[COLLECTION_NOTIFICATION_LOGS].count_documents({"type": NOTIFICATION_TYPE_FAILURE})
        == 1
    )
    assert (
        await db[COLLECTION_NOTIFICATION_LOGS].count_documents({"type": NOTIFICATION_TYPE_DLQ})
        == 1
    )

    # A 6th failure on another event updates the SAME open incident (no duplicate incident/email)
    del2_id = await _publish_and_get_delivery_id(client, token)
    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as mock_http:
        await process_delivery(
            db,
            delivery_id=del2_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_validator,
            enqueue_fn=lambda _id, **_kw: True,
        )
    assert await db[COLLECTION_INCIDENTS].count_documents({"status": "open"}) == 1
    assert (
        await db[COLLECTION_NOTIFICATION_LOGS].count_documents({"type": NOTIFICATION_TYPE_FAILURE})
        == 1
    )

    inc_list = await client.get(f"{INCIDENTS_URL}?status=open", headers=headers)
    assert inc_list.status_code == 200
    assert inc_list.json()["pagination"]["total"] == 1
    incident_id = inc_list.json()["data"][0]["incident_id"]
    assert inc_list.json()["data"][0]["endpoint_name"] == "Analytics Service"
    assert inc_list.json()["data"][0]["failure_count"] == 6

    # Recovery: a successful 200 delivery resets health and resolves the open incident
    del3_id = await _publish_and_get_delivery_id(client, token)

    def ok_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="OK")

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as mock_http:
        await process_delivery(
            db,
            delivery_id=del3_id,
            settings=test_settings,
            http_client=mock_http,
            url_validator=_noop_validator,
            enqueue_fn=lambda _id, **_kw: True,
        )

    ep_after = await db[COLLECTION_ENDPOINTS].find_one({"_id": ObjectId(endpoint_id)})
    assert ep_after is not None and ep_after["health_status"] == "healthy"
    assert ep_after["consecutive_failures"] == 0

    inc_detail = await client.get(f"{INCIDENTS_URL}/{incident_id}", headers=headers)
    assert inc_detail.status_code == 200
    assert inc_detail.json()["data"]["status"] == "resolved"
    assert inc_detail.json()["data"]["resolved_at"] is not None
    assert (
        await db[COLLECTION_NOTIFICATION_LOGS].count_documents({"type": NOTIFICATION_TYPE_RECOVERY})
        == 1
    )

    # Process pending email notifications (one succeeds, one simulates provider failure)
    logs = await db[COLLECTION_NOTIFICATION_LOGS].find({}).to_list(length=None)
    assert len(logs) == 3

    async def ok_sender(_to: str, _subj: str, _body: str, _cfg: Settings) -> str:
        return "resend_msg_123"

    async def failing_sender(_to: str, _subj: str, _body: str, _cfg: Settings) -> str:
        raise RuntimeError("SMTP down")

    sent_doc = await process_notification(
        db, notification_id=str(logs[0]["_id"]), settings=test_settings, sender_fn=ok_sender
    )
    assert sent_doc is not None and sent_doc["status"] == "sent"
    assert sent_doc["provider_message_id"] == "resend_msg_123"

    failed_doc = await process_notification(
        db, notification_id=str(logs[1]["_id"]), settings=test_settings, sender_fn=failing_sender
    )
    assert failed_doc is not None and failed_doc["status"] == "failed"
    assert "SMTP down" in failed_doc["error"]


@pytest.mark.asyncio
async def test_manual_incident_resolve_and_notification_preferences(
    client: AsyncClient, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Manual resolve marks incident resolved; disabling preferences suppresses alert creation."""
    monkeypatch.setattr(test_settings, "incident_failure_threshold", 2)
    token, endpoint_id = await _register_login_and_create_endpoint(client)
    headers = {"Authorization": f"Bearer {token}"}
    db = db_manager.get_database()

    # Check default settings then disable failure_alerts
    get_prefs = await client.get(SETTINGS_URL, headers=headers)
    assert get_prefs.status_code == 200
    assert get_prefs.json()["data"] == {
        "email": "rahul@example.com",
        "failure_alerts": True,
        "dlq_alerts": True,
        "recovery_alerts": True,
    }

    patch_prefs = await client.patch(
        SETTINGS_URL,
        headers=headers,
        json={"failure_alerts": False},
    )
    assert patch_prefs.status_code == 200
    assert patch_prefs.json()["data"]["failure_alerts"] is False

    # Trigger 2 failures -> opens incident, but failure_alert is suppressed by preference
    del_id = await _publish_and_get_delivery_id(client, token)

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as mock_http:
        for _ in range(2):
            await process_delivery(
                db,
                delivery_id=del_id,
                settings=test_settings,
                http_client=mock_http,
                url_validator=_noop_validator,
                enqueue_fn=lambda _id, **_kw: True,
            )

    assert await db[COLLECTION_INCIDENTS].count_documents({"status": "open"}) == 1
    assert (
        await db[COLLECTION_NOTIFICATION_LOGS].count_documents({"type": NOTIFICATION_TYPE_FAILURE})
        == 0
    )

    inc_doc = await db[COLLECTION_INCIDENTS].find_one({"endpoint_id": ObjectId(endpoint_id)})
    assert inc_doc is not None
    inc_id = str(inc_doc["_id"])

    resolve_resp = await client.post(f"{INCIDENTS_URL}/{inc_id}/resolve", headers=headers)
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["data"]["status"] == "resolved"

    second_resolve = await client.post(f"{INCIDENTS_URL}/{inc_id}/resolve", headers=headers)
    assert second_resolve.status_code == 409
    assert second_resolve.json()["error"]["code"] == "INCIDENT_ALREADY_RESOLVED"
