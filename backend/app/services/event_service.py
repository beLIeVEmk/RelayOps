"""Event ingestion, idempotency verification, querying, and test-event service."""

import hashlib
import json
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.config import Settings, get_settings
from app.core.constants import EVENT_STATUS_ACCEPTED
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
)
from app.models.delivery import list_deliveries_by_event_for_user
from app.models.endpoint import find_endpoint_by_id_for_user
from app.models.event import (
    create_event,
    find_event_by_id_for_user,
    find_event_by_idempotency_key,
    list_events_by_user,
)
from app.schemas.event import (
    EventDeliverySummaryData,
    EventDetailData,
    EventListItemData,
    PublishEventData,
    PublishEventRequest,
    SendTestEventData,
    SendTestEventRequest,
)
from app.services.routing_service import (
    create_deliveries_for_event,
    create_test_delivery,
    find_subscribed_endpoints,
)
from app.utils.datetime import ensure_utc, format_iso_utc
from app.utils.pagination import PaginationParams, build_pagination

_MAX_IDEMPOTENCY_KEY_LENGTH = 255


def _canonical_json(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_request_hash(
    *,
    event_type: str,
    payload: dict[str, Any],
    metadata: dict[str, Any],
) -> str:
    """Compute a deterministic SHA-256 hash of an event request body."""
    canonical = _canonical_json(
        {
            "event_type": event_type,
            "payload": payload,
            "metadata": metadata,
        }
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _enforce_payload_size(
    payload: dict[str, Any],
    metadata: dict[str, Any],
    max_bytes: int,
) -> None:
    encoded_size = len(_canonical_json({"payload": payload, "metadata": metadata}).encode("utf-8"))
    if encoded_size > max_bytes:
        raise BadRequestException(
            message=f"Event payload exceeds the maximum allowed size of {max_bytes} bytes",
            code="PAYLOAD_TOO_LARGE",
        )


def _normalize_idempotency_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None
    cleaned = raw_key.strip()
    if not cleaned:
        return None
    if len(cleaned) > _MAX_IDEMPOTENCY_KEY_LENGTH:
        raise BadRequestException(
            message=f"Idempotency-Key must be at most {_MAX_IDEMPOTENCY_KEY_LENGTH} characters",
            code="INVALID_IDEMPOTENCY_KEY",
        )
    return cleaned


def _to_publish_data(event_doc: dict[str, Any]) -> PublishEventData:
    return PublishEventData(
        event_id=str(event_doc["_id"]),
        event_type=event_doc["event_type"],
        status=EVENT_STATUS_ACCEPTED,
        matched_endpoints=event_doc["matched_endpoints"],
        created_at=format_iso_utc(event_doc["created_at"]),
    )


def _resolve_idempotency_replay(
    existing_doc: dict[str, Any],
    incoming_hash: str,
) -> PublishEventData:
    if existing_doc["request_hash"] != incoming_hash:
        raise ConflictException(
            message="Idempotency key has already been used with a different request payload",
            code="IDEMPOTENCY_CONFLICT",
        )
    return _to_publish_data(existing_doc)


async def publish_event(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    payload: PublishEventRequest,
    idempotency_key: str | None,
    settings: Settings | None = None,
) -> PublishEventData:
    """Validate, deduplicate, persist, and route an incoming event to queued deliveries."""
    cfg = settings or get_settings()
    normalized_key = _normalize_idempotency_key(idempotency_key)
    _enforce_payload_size(payload.payload, payload.metadata, cfg.max_event_payload_bytes)
    request_hash = compute_request_hash(
        event_type=payload.event_type,
        payload=payload.payload,
        metadata=payload.metadata,
    )

    if normalized_key is not None:
        existing = await find_event_by_idempotency_key(
            db, user_id=user_id, idempotency_key=normalized_key
        )
        if existing is not None:
            return _resolve_idempotency_replay(existing, request_hash)

    matched_endpoints = await find_subscribed_endpoints(
        db,
        user_id=user_id,
        event_type=payload.event_type,
    )

    try:
        event_doc = await create_event(
            db,
            user_id=user_id,
            event_type=payload.event_type,
            payload=payload.payload,
            metadata=payload.metadata,
            idempotency_key=normalized_key,
            request_hash=request_hash,
            is_test=False,
            matched_endpoints=len(matched_endpoints),
        )
    except DuplicateKeyError as exc:
        if normalized_key is None:
            raise
        existing = await find_event_by_idempotency_key(
            db, user_id=user_id, idempotency_key=normalized_key
        )
        if existing is None:
            raise ConflictException(
                message="Duplicate event conflict",
                code="IDEMPOTENCY_CONFLICT",
            ) from exc
        return _resolve_idempotency_replay(existing, request_hash)

    if matched_endpoints:
        await create_deliveries_for_event(
            db,
            user_id=user_id,
            event_id=event_doc["_id"],
            event_type=payload.event_type,
            endpoints=matched_endpoints,
            max_attempts=cfg.default_delivery_max_attempts,
        )

    return _to_publish_data(event_doc)


async def list_user_events(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    pagination: PaginationParams,
    event_type: str | None = None,
    status_filter: str | None = None,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
) -> tuple[list[EventListItemData], dict[str, int]]:
    """Return paginated event summaries belonging to the authenticated user."""
    normalized_from = ensure_utc(from_dt) if from_dt is not None else None
    normalized_to = ensure_utc(to_dt) if to_dt is not None else None
    if (
        normalized_from is not None
        and normalized_to is not None
        and normalized_from > normalized_to
    ):
        raise BadRequestException(
            message="'from' timestamp must not be later than 'to' timestamp",
            code="INVALID_DATE_RANGE",
        )

    if status_filter is not None and status_filter != EVENT_STATUS_ACCEPTED:
        return [], build_pagination(pagination.page, pagination.limit, 0)

    cleaned_type = event_type.strip() if event_type else None
    docs, total = await list_events_by_user(
        db,
        user_id=user_id,
        skip=pagination.skip,
        limit=pagination.limit,
        event_type=cleaned_type,
        from_dt=normalized_from,
        to_dt=normalized_to,
    )
    items = [
        EventListItemData(
            event_id=str(doc["_id"]),
            event_type=doc["event_type"],
            status=EVENT_STATUS_ACCEPTED,
            matched_endpoints=doc["matched_endpoints"],
            created_at=format_iso_utc(doc["created_at"]),
        )
        for doc in docs
    ]
    return items, build_pagination(pagination.page, pagination.limit, total)


async def get_user_event_detail(
    db: AsyncDatabase,
    *,
    event_id: str,
    user_id: ObjectId,
) -> EventDetailData:
    """Return full event payload and linked delivery summaries for the owner."""
    event_doc = await find_event_by_id_for_user(db, event_id=event_id, user_id=user_id)
    if event_doc is None:
        raise NotFoundException(
            message="The requested event does not exist",
            code="EVENT_NOT_FOUND",
        )

    delivery_docs = await list_deliveries_by_event_for_user(
        db,
        event_id=event_doc["_id"],
        user_id=user_id,
    )
    deliveries = [
        EventDeliverySummaryData(
            delivery_id=str(d["_id"]),
            endpoint_id=str(d["endpoint_id"]),
            status=d["status"],
        )
        for d in delivery_docs
    ]
    return EventDetailData(
        event_id=str(event_doc["_id"]),
        event_type=event_doc["event_type"],
        payload=event_doc["payload"],
        matched_endpoints=event_doc["matched_endpoints"],
        created_at=format_iso_utc(event_doc["created_at"]),
        deliveries=deliveries,
    )


async def send_test_event(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
    payload: SendTestEventRequest,
    settings: Settings | None = None,
) -> SendTestEventData:
    """Queue a synthetic test event and delivery for a specific owned endpoint."""
    cfg = settings or get_settings()
    endpoint = await find_endpoint_by_id_for_user(
        db, endpoint_id=endpoint_id, user_id=user_id
    )
    if endpoint is None:
        raise NotFoundException(
            message="The requested endpoint does not exist",
            code="ENDPOINT_NOT_FOUND",
        )
    if not endpoint["active"]:
        raise BadRequestException(
            message="Cannot send a test event to an inactive endpoint",
            code="ENDPOINT_INACTIVE",
        )

    metadata = {"source": "relayops-test"}
    _enforce_payload_size(payload.payload, metadata, cfg.max_event_payload_bytes)
    request_hash = compute_request_hash(
        event_type=payload.event_type,
        payload=payload.payload,
        metadata=metadata,
    )

    event_doc = await create_event(
        db,
        user_id=user_id,
        event_type=payload.event_type,
        payload=payload.payload,
        metadata=metadata,
        idempotency_key=None,
        request_hash=request_hash,
        is_test=True,
        matched_endpoints=1,
    )
    delivery_doc = await create_test_delivery(
        db,
        user_id=user_id,
        event_id=event_doc["_id"],
        event_type=payload.event_type,
        endpoint=endpoint,
        max_attempts=cfg.default_delivery_max_attempts,
    )
    return SendTestEventData(
        event_id=str(event_doc["_id"]),
        delivery_id=str(delivery_doc["_id"]),
        status=delivery_doc["status"],
    )
