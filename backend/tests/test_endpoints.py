"""Integration tests for Phase 2 Endpoint Management APIs."""

import pytest
from bson import ObjectId
from httpx import AsyncClient

from app.config import Settings
from app.core.constants import COLLECTION_ENDPOINTS
from app.core.signing import decrypt_secret
from app.database import db_manager

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
ENDPOINTS_URL = "/api/v1/endpoints"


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


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_create_endpoint_encrypts_secret_and_never_exposes_it_in_get(
    client: AsyncClient, test_settings: Settings
) -> None:
    """Creating an endpoint returns a one-time secret, encrypts it in MongoDB, and hides it on GET."""
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")

    create_resp = await client.post(
        ENDPOINTS_URL,
        headers=_auth_headers(token),
        json={
            "name": "Inventory Service",
            "url": "https://inventory.example.com/webhooks/orders",
            "event_types": ["order.created", "order.cancelled", "order.created"],
        },
    )
    assert create_resp.status_code == 201
    body = create_resp.json()
    assert body["success"] is True
    assert body["message"] == "Endpoint registered successfully"

    data = body["data"]
    endpoint_id = data["endpoint_id"]
    one_time_secret = data["signing_secret"]
    assert one_time_secret.startswith("whsec_")
    assert data["name"] == "Inventory Service"
    assert data["url"] == "https://inventory.example.com/webhooks/orders"
    assert data["event_types"] == ["order.created", "order.cancelled"]
    assert data["active"] is True
    assert data["created_at"].endswith("Z")

    db = db_manager.get_database()
    stored = await db[COLLECTION_ENDPOINTS].find_one({"_id": ObjectId(endpoint_id)})
    assert stored is not None
    assert stored["signing_secret_encrypted"] != one_time_secret
    assert decrypt_secret(stored["signing_secret_encrypted"], settings=test_settings) == one_time_secret
    assert stored["health_status"] == "healthy"
    assert stored["consecutive_failures"] == 0

    indexes = await db[COLLECTION_ENDPOINTS].index_information()
    assert "idx_endpoints_user_active_event_types" in indexes
    assert "idx_endpoints_user_created_at" in indexes
    assert "idx_endpoints_event_types_active" not in indexes

    list_resp = await client.get(ENDPOINTS_URL, headers=_auth_headers(token))
    assert list_resp.status_code == 200
    list_body = list_resp.json()
    assert list_body["pagination"] == {"page": 1, "limit": 20, "total": 1}
    assert len(list_body["data"]) == 1
    assert "signing_secret" not in list_body["data"][0]
    assert "signing_secret_encrypted" not in list_body["data"][0]
    assert list_body["data"][0]["health_status"] == "healthy"

    detail_resp = await client.get(
        f"{ENDPOINTS_URL}/{endpoint_id}", headers=_auth_headers(token)
    )
    assert detail_resp.status_code == 200
    detail_data = detail_resp.json()["data"]
    assert detail_data["endpoint_id"] == endpoint_id
    assert "signing_secret" not in detail_data
    assert "signing_secret_encrypted" not in detail_data


@pytest.mark.asyncio
async def test_create_endpoint_rejects_ssrf_and_invalid_inputs(client: AsyncClient) -> None:
    """Endpoint creation rejects localhost/private URLs, unauthenticated calls, and bad payloads."""
    unauth = await client.post(
        ENDPOINTS_URL,
        json={
            "name": "No Auth",
            "url": "https://inventory.example.com/webhooks",
            "event_types": ["order.created"],
        },
    )
    assert unauth.status_code == 401

    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")

    ssrf_resp = await client.post(
        ENDPOINTS_URL,
        headers=_auth_headers(token),
        json={
            "name": "Local Metadata",
            "url": "http://169.254.169.254/latest/meta-data/",
            "event_types": ["order.created"],
        },
    )
    assert ssrf_resp.status_code == 400
    assert ssrf_resp.json()["error"]["code"] == "INVALID_WEBHOOK_URL"

    localhost_resp = await client.post(
        ENDPOINTS_URL,
        headers=_auth_headers(token),
        json={
            "name": "Localhost",
            "url": "http://127.0.0.1:9000/webhooks",
            "event_types": ["order.created"],
        },
    )
    assert localhost_resp.status_code == 400
    assert localhost_resp.json()["error"]["code"] == "INVALID_WEBHOOK_URL"

    empty_events_resp = await client.post(
        ENDPOINTS_URL,
        headers=_auth_headers(token),
        json={
            "name": "Empty Events",
            "url": "https://inventory.example.com/webhooks",
            "event_types": [],
        },
    )
    assert empty_events_resp.status_code == 422


@pytest.mark.asyncio
async def test_list_endpoints_pagination_and_cross_user_isolation(client: AsyncClient) -> None:
    """Users only see their own endpoints, with accurate pagination and 404 on cross-user access."""
    token_a = await _register_and_login(client, name="User A", email="usera@example.com")
    token_b = await _register_and_login(client, name="User B", email="userb@example.com")

    created_ids: list[str] = []
    for idx in range(3):
        resp = await client.post(
            ENDPOINTS_URL,
            headers=_auth_headers(token_a),
            json={
                "name": f"Service {idx}",
                "url": f"https://service{idx}.example.com/webhooks",
                "event_types": ["order.created"],
            },
        )
        assert resp.status_code == 201
        created_ids.append(resp.json()["data"]["endpoint_id"])

    page1 = await client.get(f"{ENDPOINTS_URL}?page=1&limit=2", headers=_auth_headers(token_a))
    assert page1.status_code == 200
    assert len(page1.json()["data"]) == 2
    assert page1.json()["pagination"] == {"page": 1, "limit": 2, "total": 3}

    page2 = await client.get(f"{ENDPOINTS_URL}?page=2&limit=2", headers=_auth_headers(token_a))
    assert page2.status_code == 200
    assert len(page2.json()["data"]) == 1
    assert page2.json()["pagination"] == {"page": 2, "limit": 2, "total": 3}

    user_b_list = await client.get(ENDPOINTS_URL, headers=_auth_headers(token_b))
    assert user_b_list.status_code == 200
    assert user_b_list.json()["data"] == []
    assert user_b_list.json()["pagination"]["total"] == 0

    target_id = created_ids[0]
    assert (
        await client.get(f"{ENDPOINTS_URL}/{target_id}", headers=_auth_headers(token_b))
    ).status_code == 404
    assert (
        await client.patch(
            f"{ENDPOINTS_URL}/{target_id}",
            headers=_auth_headers(token_b),
            json={"name": "Hijacked"},
        )
    ).status_code == 404
    assert (
        await client.delete(f"{ENDPOINTS_URL}/{target_id}", headers=_auth_headers(token_b))
    ).status_code == 404
    assert (
        await client.post(
            f"{ENDPOINTS_URL}/{target_id}/rotate-secret", headers=_auth_headers(token_b)
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_update_deactivate_and_rotate_secret(
    client: AsyncClient, test_settings: Settings
) -> None:
    """PATCH updates partially, DELETE soft-deactivates, and rotate-secret keeps transition metadata."""
    token = await _register_and_login(client, name="Rahul", email="rahul@example.com")

    create_resp = await client.post(
        ENDPOINTS_URL,
        headers=_auth_headers(token),
        json={
            "name": "Inventory Service",
            "url": "https://inventory.example.com/webhooks/orders",
            "event_types": ["order.created", "order.cancelled"],
        },
    )
    endpoint_id = create_resp.json()["data"]["endpoint_id"]
    initial_secret = create_resp.json()["data"]["signing_secret"]

    empty_patch = await client.patch(
        f"{ENDPOINTS_URL}/{endpoint_id}",
        headers=_auth_headers(token),
        json={},
    )
    assert empty_patch.status_code == 400
    assert empty_patch.json()["error"]["code"] == "EMPTY_UPDATE"

    bad_url_patch = await client.patch(
        f"{ENDPOINTS_URL}/{endpoint_id}",
        headers=_auth_headers(token),
        json={"url": "http://10.0.0.5/hook"},
    )
    assert bad_url_patch.status_code == 400
    assert bad_url_patch.json()["error"]["code"] == "INVALID_WEBHOOK_URL"

    patch_resp = await client.patch(
        f"{ENDPOINTS_URL}/{endpoint_id}",
        headers=_auth_headers(token),
        json={
            "name": "Updated Inventory Service",
            "url": "https://inventory.example.com/api/webhooks",
            "event_types": ["order.created"],
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["message"] == "Endpoint updated successfully"
    assert patch_resp.json()["data"] == {
        "endpoint_id": endpoint_id,
        "name": "Updated Inventory Service",
        "url": "https://inventory.example.com/api/webhooks",
        "event_types": ["order.created"],
        "active": True,
    }

    rotate_resp = await client.post(
        f"{ENDPOINTS_URL}/{endpoint_id}/rotate-secret",
        headers=_auth_headers(token),
    )
    assert rotate_resp.status_code == 200
    assert rotate_resp.json()["message"] == "Signing secret rotated successfully"
    rotated_secret = rotate_resp.json()["data"]["signing_secret"]
    assert rotated_secret.startswith("whsec_")
    assert rotated_secret != initial_secret

    db = db_manager.get_database()
    stored_after_rotate = await db[COLLECTION_ENDPOINTS].find_one({"_id": ObjectId(endpoint_id)})
    assert stored_after_rotate is not None
    assert (
        decrypt_secret(stored_after_rotate["signing_secret_encrypted"], settings=test_settings)
        == rotated_secret
    )
    assert (
        decrypt_secret(
            stored_after_rotate["previous_signing_secret_encrypted"],
            settings=test_settings,
        )
        == initial_secret
    )
    assert stored_after_rotate["previous_secret_expires_at"] is not None

    delete_resp = await client.delete(
        f"{ENDPOINTS_URL}/{endpoint_id}", headers=_auth_headers(token)
    )
    assert delete_resp.status_code == 200
    assert delete_resp.json()["message"] == "Endpoint deactivated successfully"

    after_delete = await client.get(
        f"{ENDPOINTS_URL}/{endpoint_id}", headers=_auth_headers(token)
    )
    assert after_delete.status_code == 200
    assert after_delete.json()["data"]["active"] is False

    missing_resp = await client.get(
        f"{ENDPOINTS_URL}/not-a-valid-object-id", headers=_auth_headers(token)
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"]["code"] == "ENDPOINT_NOT_FOUND"
