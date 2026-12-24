"""Business logic for webhook endpoint registration, updates, and secret rotation."""

from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.core.constants import COLLECTION_ENDPOINTS, ENDPOINT_HEALTH_HEALTHY
from app.core.exceptions import BadRequestException, NotFoundException
from app.core.signing import encrypt_secret, generate_signing_secret
from app.core.url_security import validate_webhook_url
from app.schemas.endpoint import (
    CreateEndpointRequest,
    EndpointCreatedData,
    EndpointSummaryData,
    EndpointUpdatedData,
    RotateSecretData,
    UpdateEndpointRequest,
)
from app.utils.datetime import format_iso_utc, utc_now
from app.utils.helpers import require_object_id
from app.utils.pagination import PaginationParams, build_pagination

_ENDPOINT_NOT_FOUND_MSG = "The requested endpoint does not exist"


async def register_endpoint(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    payload: CreateEndpointRequest,
    settings: Settings | None = None,
) -> EndpointCreatedData:
    """Validate URL/subscriptions, encrypt a new signing secret, and persist endpoint."""
    cfg = settings or get_settings()
    if len(payload.event_types) > cfg.max_endpoint_event_types:
        raise BadRequestException(
            message=f"An endpoint may subscribe to at most {cfg.max_endpoint_event_types} event types",
            code="TOO_MANY_EVENT_TYPES",
        )

    validated_url = await validate_webhook_url(payload.url, settings=cfg)
    plaintext_secret = generate_signing_secret()
    now = utc_now()

    document: dict[str, Any] = {
        "user_id": user_id,
        "name": payload.name,
        "url": validated_url,
        "event_types": payload.event_types,
        "signing_secret_encrypted": encrypt_secret(plaintext_secret, settings=cfg),
        "previous_signing_secret_encrypted": None,
        "previous_secret_expires_at": None,
        "secret_rotated_at": None,
        "active": True,
        "health_status": ENDPOINT_HEALTH_HEALTHY,
        "consecutive_failures": 0,
        "created_at": now,
        "updated_at": now,
    }
    result = await db[COLLECTION_ENDPOINTS].insert_one(document)

    return EndpointCreatedData(
        endpoint_id=str(result.inserted_id),
        name=document["name"],
        url=document["url"],
        event_types=document["event_types"],
        active=True,
        signing_secret=plaintext_secret,
        created_at=format_iso_utc(now),
    )


async def list_user_endpoints(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    pagination: PaginationParams,
) -> tuple[list[EndpointSummaryData], dict[str, int]]:
    """List paginated endpoints owned by the authenticated user."""
    query = {"user_id": user_id}
    collection = db[COLLECTION_ENDPOINTS]
    total = await collection.count_documents(query)
    docs = await (
        collection.find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(pagination.skip)
        .limit(pagination.limit)
        .to_list(length=pagination.limit)
    )
    summaries = [
        EndpointSummaryData(
            endpoint_id=str(doc["_id"]),
            name=doc["name"],
            url=doc["url"],
            event_types=doc["event_types"],
            active=doc["active"],
            health_status=doc["health_status"],
            created_at=format_iso_utc(doc["created_at"]),
        )
        for doc in docs
    ]
    return summaries, build_pagination(pagination.page, pagination.limit, total)


async def get_user_endpoint(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
) -> EndpointSummaryData:
    """Retrieve a single endpoint owned by the authenticated user."""
    oid = require_object_id(endpoint_id, code="ENDPOINT_NOT_FOUND", message=_ENDPOINT_NOT_FOUND_MSG)
    doc = await db[COLLECTION_ENDPOINTS].find_one({"_id": oid, "user_id": user_id})
    if doc is None:
        raise NotFoundException(message=_ENDPOINT_NOT_FOUND_MSG, code="ENDPOINT_NOT_FOUND")

    return EndpointSummaryData(
        endpoint_id=str(doc["_id"]),
        name=doc["name"],
        url=doc["url"],
        event_types=doc["event_types"],
        active=doc["active"],
        health_status=doc["health_status"],
        created_at=format_iso_utc(doc["created_at"]),
    )


async def update_user_endpoint(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
    payload: UpdateEndpointRequest,
    settings: Settings | None = None,
) -> EndpointUpdatedData:
    """Partially update an endpoint after verifying ownership and URL safety."""
    cfg = settings or get_settings()
    updates: dict[str, Any] = {}

    if payload.name is not None:
        updates["name"] = payload.name
    if payload.url is not None:
        updates["url"] = await validate_webhook_url(payload.url, settings=cfg)
    if payload.event_types is not None:
        if len(payload.event_types) > cfg.max_endpoint_event_types:
            raise BadRequestException(
                message=f"An endpoint may subscribe to at most {cfg.max_endpoint_event_types} event types",
                code="TOO_MANY_EVENT_TYPES",
            )
        updates["event_types"] = payload.event_types
    if payload.active is not None:
        updates["active"] = payload.active

    if not updates:
        raise BadRequestException(
            message="At least one field must be provided for update",
            code="EMPTY_UPDATE",
        )

    oid = require_object_id(endpoint_id, code="ENDPOINT_NOT_FOUND", message=_ENDPOINT_NOT_FOUND_MSG)
    updates["updated_at"] = utc_now()
    doc = await db[COLLECTION_ENDPOINTS].find_one_and_update(
        {"_id": oid, "user_id": user_id},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        raise NotFoundException(message=_ENDPOINT_NOT_FOUND_MSG, code="ENDPOINT_NOT_FOUND")

    return EndpointUpdatedData(
        endpoint_id=str(doc["_id"]),
        name=doc["name"],
        url=doc["url"],
        event_types=doc["event_types"],
        active=doc["active"],
    )


async def deactivate_user_endpoint(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
) -> None:
    """Soft-delete/deactivate an endpoint while preserving historical records."""
    oid = require_object_id(endpoint_id, code="ENDPOINT_NOT_FOUND", message=_ENDPOINT_NOT_FOUND_MSG)
    doc = await db[COLLECTION_ENDPOINTS].find_one_and_update(
        {"_id": oid, "user_id": user_id},
        {"$set": {"active": False, "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        raise NotFoundException(message=_ENDPOINT_NOT_FOUND_MSG, code="ENDPOINT_NOT_FOUND")


async def rotate_user_endpoint_secret(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
    settings: Settings | None = None,
) -> RotateSecretData:
    """Generate a new signing secret and retain the previous secret for a grace window."""
    cfg = settings or get_settings()
    oid = require_object_id(endpoint_id, code="ENDPOINT_NOT_FOUND", message=_ENDPOINT_NOT_FOUND_MSG)
    collection = db[COLLECTION_ENDPOINTS]
    existing = await collection.find_one({"_id": oid, "user_id": user_id})
    if existing is None:
        raise NotFoundException(message=_ENDPOINT_NOT_FOUND_MSG, code="ENDPOINT_NOT_FOUND")

    new_plaintext_secret = generate_signing_secret()
    now = utc_now()
    grace_until = now + timedelta(hours=cfg.secret_rotation_grace_hours)

    updated = await collection.find_one_and_update(
        {"_id": oid, "user_id": user_id},
        {
            "$set": {
                "signing_secret_encrypted": encrypt_secret(new_plaintext_secret, settings=cfg),
                "previous_signing_secret_encrypted": existing["signing_secret_encrypted"],
                "previous_secret_expires_at": grace_until,
                "secret_rotated_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise NotFoundException(message=_ENDPOINT_NOT_FOUND_MSG, code="ENDPOINT_NOT_FOUND")

    return RotateSecretData(
        endpoint_id=str(updated["_id"]),
        signing_secret=new_plaintext_secret,
    )
