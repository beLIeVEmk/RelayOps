"""Business logic for webhook endpoint registration, updates, and secret rotation."""

from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.core.signing import encrypt_secret, generate_signing_secret
from app.core.url_security import validate_webhook_url
from app.models.endpoint import (
    create_endpoint,
    find_endpoint_by_id_for_user,
    list_endpoints_by_user,
    rotate_endpoint_secret_for_user,
    update_endpoint_for_user,
)
from app.schemas.endpoint import (
    CreateEndpointRequest,
    EndpointCreatedData,
    EndpointSummaryData,
    EndpointUpdatedData,
    RotateSecretData,
    UpdateEndpointRequest,
)
from app.utils.datetime import format_iso_utc, utc_now
from app.utils.pagination import PaginationParams, build_pagination


def _not_found() -> NotFoundException:
    return NotFoundException(
        message="The requested endpoint does not exist",
        code="ENDPOINT_NOT_FOUND",
    )


def _enforce_subscription_limit(event_types: list[str], settings: Settings) -> None:
    if len(event_types) > settings.max_endpoint_event_types:
        raise BadRequestException(
            message=f"An endpoint may subscribe to at most {settings.max_endpoint_event_types} event types",
            code="TOO_MANY_EVENT_TYPES",
        )


def _to_summary(doc: dict[str, Any]) -> EndpointSummaryData:
    return EndpointSummaryData(
        endpoint_id=str(doc["_id"]),
        name=doc["name"],
        url=doc["url"],
        event_types=doc["event_types"],
        active=doc["active"],
        health_status=doc["health_status"],
        created_at=format_iso_utc(doc["created_at"]),
    )


async def register_endpoint(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    payload: CreateEndpointRequest,
    settings: Settings | None = None,
) -> EndpointCreatedData:
    """Validate URL/subscriptions, encrypt a new signing secret, and persist endpoint."""
    cfg = settings or get_settings()
    _enforce_subscription_limit(payload.event_types, cfg)
    validated_url = await validate_webhook_url(payload.url, settings=cfg)

    plaintext_secret = generate_signing_secret()
    encrypted_secret = encrypt_secret(plaintext_secret, settings=cfg)

    doc = await create_endpoint(
        db,
        user_id=user_id,
        name=payload.name,
        url=validated_url,
        event_types=payload.event_types,
        signing_secret_encrypted=encrypted_secret,
    )

    return EndpointCreatedData(
        endpoint_id=str(doc["_id"]),
        name=doc["name"],
        url=doc["url"],
        event_types=doc["event_types"],
        active=doc["active"],
        signing_secret=plaintext_secret,
        created_at=format_iso_utc(doc["created_at"]),
    )


async def list_user_endpoints(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    pagination: PaginationParams,
) -> tuple[list[EndpointSummaryData], dict[str, int]]:
    """List paginated endpoints owned by the authenticated user."""
    docs, total = await list_endpoints_by_user(
        db,
        user_id=user_id,
        skip=pagination.skip,
        limit=pagination.limit,
    )
    summaries = [_to_summary(doc) for doc in docs]
    meta = build_pagination(pagination.page, pagination.limit, total)
    return summaries, meta


async def get_user_endpoint(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
) -> EndpointSummaryData:
    """Retrieve a single endpoint owned by the authenticated user."""
    doc = await find_endpoint_by_id_for_user(db, endpoint_id=endpoint_id, user_id=user_id)
    if doc is None:
        raise _not_found()
    return _to_summary(doc)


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
        _enforce_subscription_limit(payload.event_types, cfg)
        updates["event_types"] = payload.event_types
    if payload.active is not None:
        updates["active"] = payload.active

    if not updates:
        raise BadRequestException(
            message="At least one field must be provided for update",
            code="EMPTY_UPDATE",
        )

    doc = await update_endpoint_for_user(
        db,
        endpoint_id=endpoint_id,
        user_id=user_id,
        updates=updates,
    )
    if doc is None:
        raise _not_found()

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
    doc = await update_endpoint_for_user(
        db,
        endpoint_id=endpoint_id,
        user_id=user_id,
        updates={"active": False},
    )
    if doc is None:
        raise _not_found()


async def rotate_user_endpoint_secret(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
    settings: Settings | None = None,
) -> RotateSecretData:
    """Generate a new signing secret and keep the old secret during a transition window."""
    cfg = settings or get_settings()
    existing = await find_endpoint_by_id_for_user(db, endpoint_id=endpoint_id, user_id=user_id)
    if existing is None:
        raise _not_found()

    new_plaintext_secret = generate_signing_secret()
    new_encrypted_secret = encrypt_secret(new_plaintext_secret, settings=cfg)
    grace_until = utc_now() + timedelta(hours=cfg.secret_rotation_grace_hours)

    updated = await rotate_endpoint_secret_for_user(
        db,
        endpoint_id=endpoint_id,
        user_id=user_id,
        new_secret_encrypted=new_encrypted_secret,
        previous_secret_encrypted=existing["signing_secret_encrypted"],
        previous_secret_expires_at=grace_until,
    )
    if updated is None:
        raise _not_found()

    return RotateSecretData(
        endpoint_id=str(updated["_id"]),
        signing_secret=new_plaintext_secret,
    )
