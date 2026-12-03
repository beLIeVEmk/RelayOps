"""Tests for authentication APIs and security primitives."""

from datetime import timedelta

import jwt
import pytest
from httpx import AsyncClient

from app.config import Settings
from app.core.constants import COLLECTION_USERS, DEFAULT_NOTIFICATION_PREFERENCES
from app.database import db_manager
from app.utils.datetime import utc_now

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
ME_URL = "/api/v1/auth/me"


@pytest.mark.asyncio
async def test_register_user_success(client: AsyncClient) -> None:
    """Registering a valid user persists an Argon2 hash and omits secrets from response."""
    payload = {
        "name": "Rahul",
        "email": "Rahul@Example.com",
        "password": "StrongPassword123",
    }
    response = await client.post(REGISTER_URL, json=payload)

    assert response.status_code == 201
    body = response.json()
    assert body["success"] is True
    assert body["message"] == "Account created successfully"
    data = body["data"]
    assert data["name"] == "Rahul"
    assert data["email"] == "rahul@example.com"
    assert "user_id" in data and len(data["user_id"]) == 24
    assert "password" not in data
    assert "password_hash" not in data

    db = db_manager.get_database()
    stored = await db[COLLECTION_USERS].find_one({"email": "rahul@example.com"})
    assert stored is not None
    assert stored["password_hash"].startswith("$argon2")
    assert stored["notification_preferences"] == DEFAULT_NOTIFICATION_PREFERENCES


@pytest.mark.asyncio
async def test_register_duplicate_email_rejected(client: AsyncClient) -> None:
    """Registering with an already registered email returns 409 conflict."""
    payload = {
        "name": "Rahul",
        "email": "rahul@example.com",
        "password": "StrongPassword123",
    }
    first = await client.post(REGISTER_URL, json=payload)
    assert first.status_code == 201

    second = await client.post(
        REGISTER_URL,
        json={
            "name": "Another User",
            "email": "RAHUL@example.com",
            "password": "AnotherPassword123",
        },
    )
    assert second.status_code == 409
    body = second.json()
    assert body["success"] is False
    assert body["error"]["code"] == "EMAIL_ALREADY_EXISTS"


@pytest.mark.asyncio
async def test_register_invalid_payload_rejected(client: AsyncClient) -> None:
    """Short passwords, blank names, and invalid emails fail validation with 422."""
    bad_password = await client.post(
        REGISTER_URL,
        json={"name": "Rahul", "email": "rahul@example.com", "password": "short"},
    )
    assert bad_password.status_code == 422
    assert bad_password.json()["success"] is False
    assert bad_password.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_email = await client.post(
        REGISTER_URL,
        json={"name": "Rahul", "email": "not-an-email", "password": "StrongPassword123"},
    )
    assert bad_email.status_code == 422

    blank_name = await client.post(
        REGISTER_URL,
        json={"name": "   ", "email": "rahul@example.com", "password": "StrongPassword123"},
    )
    assert blank_name.status_code == 422


@pytest.mark.asyncio
async def test_login_success_and_get_me(client: AsyncClient) -> None:
    """Logging in returns a valid JWT that works on GET /api/v1/auth/me."""
    register_resp = await client.post(
        REGISTER_URL,
        json={
            "name": "Rahul",
            "email": "rahul@example.com",
            "password": "StrongPassword123",
        },
    )
    user_id = register_resp.json()["data"]["user_id"]

    login_resp = await client.post(
        LOGIN_URL,
        json={"email": "rahul@example.com", "password": "StrongPassword123"},
    )
    assert login_resp.status_code == 200
    login_body = login_resp.json()
    assert login_body["success"] is True
    assert login_body["message"] == "Login successful"
    login_data = login_body["data"]
    assert login_data["token_type"] == "bearer"
    assert login_data["expires_in"] == 3600
    assert login_data["user"] == {
        "id": user_id,
        "name": "Rahul",
        "email": "rahul@example.com",
    }

    token = login_data["access_token"]
    me_resp = await client.get(
        ME_URL,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["success"] is True
    assert me_body["data"]["id"] == user_id
    assert me_body["data"]["name"] == "Rahul"
    assert me_body["data"]["email"] == "rahul@example.com"
    assert me_body["data"]["created_at"].endswith("Z")
    assert "password_hash" not in me_body["data"]


@pytest.mark.asyncio
async def test_login_invalid_credentials_rejected(client: AsyncClient) -> None:
    """Wrong password or unknown email returns 401 INVALID_CREDENTIALS."""
    await client.post(
        REGISTER_URL,
        json={
            "name": "Rahul",
            "email": "rahul@example.com",
            "password": "StrongPassword123",
        },
    )

    wrong_pw = await client.post(
        LOGIN_URL,
        json={"email": "rahul@example.com", "password": "WrongPassword123"},
    )
    assert wrong_pw.status_code == 401
    assert wrong_pw.json() == {
        "success": False,
        "error": {
            "code": "INVALID_CREDENTIALS",
            "message": "Invalid email or password",
        },
    }

    unknown_email = await client.post(
        LOGIN_URL,
        json={"email": "nobody@example.com", "password": "StrongPassword123"},
    )
    assert unknown_email.status_code == 401
    assert unknown_email.json()["error"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_auth_me_rejects_missing_invalid_and_expired_tokens(
    client: AsyncClient, test_settings: Settings
) -> None:
    """Protected routes reject missing, malformed, wrong-secret, and expired JWTs."""
    missing_resp = await client.get(ME_URL)
    assert missing_resp.status_code == 401
    assert missing_resp.json()["success"] is False
    assert missing_resp.json()["error"]["code"] == "UNAUTHORIZED"

    invalid_resp = await client.get(
        ME_URL,
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert invalid_resp.status_code == 401
    assert invalid_resp.json()["error"]["code"] == "INVALID_TOKEN"

    now = utc_now()
    expired_token = jwt.encode(
        {
            "sub": "507f1f77bcf86cd799439011",
            "email": "rahul@example.com",
            "type": "access",
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(hours=1),
        },
        test_settings.jwt_secret_key,
        algorithm=test_settings.jwt_algorithm,
    )
    expired_resp = await client.get(
        ME_URL,
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired_resp.status_code == 401
    assert expired_resp.json()["error"]["code"] == "INVALID_TOKEN"

    wrong_secret_token = jwt.encode(
        {
            "sub": "507f1f77bcf86cd799439011",
            "email": "rahul@example.com",
            "type": "access",
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        "completely-wrong-secret-key-for-testing",
        algorithm=test_settings.jwt_algorithm,
    )
    wrong_secret_resp = await client.get(
        ME_URL,
        headers={"Authorization": f"Bearer {wrong_secret_token}"},
    )
    assert wrong_secret_resp.status_code == 401
    assert wrong_secret_resp.json()["error"]["code"] == "INVALID_TOKEN"


@pytest.mark.asyncio
async def test_auth_me_rejects_deleted_user_and_verifies_indexes(client: AsyncClient) -> None:
    """Valid JWT for a deleted user returns 401, and users collection has expected indexes."""
    reg = await client.post(
        REGISTER_URL,
        json={
            "name": "Rahul",
            "email": "rahul@example.com",
            "password": "StrongPassword123",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        LOGIN_URL,
        json={"email": "rahul@example.com", "password": "StrongPassword123"},
    )
    token = login.json()["data"]["access_token"]

    db = db_manager.get_database()
    indexes = await db[COLLECTION_USERS].index_information()
    assert "uniq_users_email" in indexes
    assert indexes["uniq_users_email"].get("unique") is True
    assert "idx_users_created_at" in indexes

    await db[COLLECTION_USERS].delete_many({"email": "rahul@example.com"})
    me_resp = await client.get(ME_URL, headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 401
    assert me_resp.json()["error"]["code"] == "INVALID_TOKEN"
