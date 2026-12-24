"""Event ingestion, idempotency verification, querying, and test-event service."""

import asyncio
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.config import Settings, get_settings
from app.core.constants import (
    COLLECTION_DELIVERIES,
    COLLECTION_ENDPOINTS,
    COLLECTION_EVENTS,
    EVENT_STATUS_ACCEPTED,
)
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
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
    create_queued_deliveries,
    route_event_to_deliveries,
)
from app.utils.datetime import ensure_utc, format_iso_utc, utc_now
from app.utils.helpers import canonical_json, require_object_id, sha256_hex
from app.utils.pagination import PaginationParams, build_pagination
from app.workers.delivery_worker import enqueue_delivery_task

_MAX_IDEMPOTENCY_KEY_LENGTH = 255


def compute_request_hash(
    *,
    event_type: str,
    payload: dict[str, Any],
    metadata: dict[str, Any],
) -> str:
    """Compute a deterministic SHA-256 hash of an event request body."""
    return sha256_hex(
        canonical_json({"event_type": event_type, "payload": payload, "metadata": metadata})
    )


def _validate_payload_and_key(
    payload: dict[str, Any],
    metadata: dict[str, Any],
    idempotency_key: str | None,
    max_bytes: int,
) -> str | None:
    encoded_size = len(canonical_json({"payload": payload, "metadata": metadata}).encode("utf-8"))
    if encoded_size > max_bytes:
        raise BadRequestException(
            message=f"Event payload exceeds the maximum allowed size of {max_bytes} bytes",
            code="PAYLOAD_TOO_LARGE",
        )
    if idempotency_key is None:
        return None
    cleaned = idempotency_key.strip()
    if not cleaned:
        return None
    if len(cleaned) > _MAX_IDEMPOTENCY_KEY_LENGTH:
        raise BadRequestException(
            message=f"Idempotency-Key must be at most {_MAX_IDEMPOTENCY_KEY_LENGTH} characters",
            code="INVALID_IDEMPOTENCY_KEY",
        )
    return cleaned


async def publish_event(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    payload: PublishEventRequest,
    idempotency_key: str | None,
    settings: Settings | None = None,
) -> PublishEventData:
    """Validate, deduplicate, persist, route, and enqueue an incoming event."""
    cfg = settings or get_settings()
    normalized_key = _validate_payload_and_key(
        payload.payload, payload.metadata, idempotency_key, cfg.max_event_payload_bytes
    )
    request_hash = compute_request_hash(
        event_type=payload.event_type,
        payload=payload.payload,
        metadata=payload.metadata,
    )
    events = db[COLLECTION_EVENTS]

    if normalized_key is not None:
        existing = await events.find_one(
            {"user_id": user_id, "idempotency_key": normalized_key}
        )
        if existing is not None:
            if existing["request_hash"] != request_hash:
                raise ConflictException(
                    message="Idempotency key has already been used with a different request payload",
                    code="IDEMPOTENCY_CONFLICT",
                )
            return PublishEventData(
                event_id=str(existing["_id"]),
                event_type=existing["event_type"],
                status=EVENT_STATUS_ACCEPTED,
                matched_endpoints=existing["matched_endpoints"],
                created_at=format_iso_utc(existing["created_at"]),
            )

    matched_endpoints = await route_event_to_deliveries(
        db, user_id=user_id, event_type=payload.event_type
    )
    if not matched_endpoints:
        raise BadRequestException(
            message=f'No active endpoints match event type "{payload.event_type}"',
            code="NO_MATCHING_ENDPOINTS",
        )
    now = utc_now()
    event_doc: dict[str, Any] = {
        "user_id": user_id,
        "event_type": payload.event_type,
        "payload": payload.payload,
        "metadata": payload.metadata,
        "idempotency_key": normalized_key,
        "request_hash": request_hash,
        "is_test": False,
        "matched_endpoints": len(matched_endpoints),
        "created_at": now,
    }

    try:
        result = await events.insert_one(event_doc)
        event_doc["_id"] = result.inserted_id
    except DuplicateKeyError as exc:
        if normalized_key is None:
            raise
        existing = await events.find_one(
            {"user_id": user_id, "idempotency_key": normalized_key}
        )
        if existing is None or existing["request_hash"] != request_hash:
            raise ConflictException(
                message="Idempotency key has already been used with a different request payload",
                code="IDEMPOTENCY_CONFLICT",
            ) from exc
        return PublishEventData(
            event_id=str(existing["_id"]),
            event_type=existing["event_type"],
            status=EVENT_STATUS_ACCEPTED,
            matched_endpoints=existing["matched_endpoints"],
            created_at=format_iso_utc(existing["created_at"]),
        )

    deliveries = await create_queued_deliveries(
        db,
        user_id=user_id,
        event_id=event_doc["_id"],
        event_type=payload.event_type,
        endpoints=matched_endpoints,
        max_attempts=cfg.default_delivery_max_attempts,
    )
    for delivery in deliveries:
        await asyncio.to_thread(enqueue_delivery_task, str(delivery["_id"]))

    return PublishEventData(
        event_id=str(event_doc["_id"]),
        event_type=event_doc["event_type"],
        status=EVENT_STATUS_ACCEPTED,
        matched_endpoints=event_doc["matched_endpoints"],
        created_at=format_iso_utc(now),
    )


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
    if normalized_from and normalized_to and normalized_from > normalized_to:
        raise BadRequestException(
            message="'from' timestamp must not be later than 'to' timestamp",
            code="INVALID_DATE_RANGE",
        )

    if status_filter is not None and status_filter != EVENT_STATUS_ACCEPTED:
        return [], build_pagination(pagination.page, pagination.limit, 0)

    query: dict[str, Any] = {"user_id": user_id}
    if event_type and event_type.strip():
        query["event_type"] = event_type.strip()
    if normalized_from is not None or normalized_to is not None:
        created_filter: dict[str, datetime] = {}
        if normalized_from is not None:
            created_filter["$gte"] = normalized_from
        if normalized_to is not None:
            created_filter["$lte"] = normalized_to
        query["created_at"] = created_filter

    collection = db[COLLECTION_EVENTS]
    total = await collection.count_documents(query)
    docs = await (
        collection.find(query, {"payload": 0, "metadata": 0, "request_hash": 0})
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(pagination.skip)
        .limit(pagination.limit)
        .to_list(length=pagination.limit)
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
    oid = require_object_id(
        event_id, code="EVENT_NOT_FOUND", message="The requested event does not exist"
    )
    event_doc = await db[COLLECTION_EVENTS].find_one({"_id": oid, "user_id": user_id})
    if event_doc is None:
        raise NotFoundException(
            message="The requested event does not exist",
            code="EVENT_NOT_FOUND",
        )

    delivery_docs = await (
        db[COLLECTION_DELIVERIES]
        .find({"event_id": oid, "user_id": user_id}, {"_id": 1, "endpoint_id": 1, "status": 1})
        .sort([("created_at", ASCENDING), ("_id", ASCENDING)])
        .to_list(length=None)
    )
    return EventDetailData(
        event_id=str(event_doc["_id"]),
        event_type=event_doc["event_type"],
        payload=event_doc["payload"],
        matched_endpoints=event_doc["matched_endpoints"],
        created_at=format_iso_utc(event_doc["created_at"]),
        deliveries=[
            EventDeliverySummaryData(
                delivery_id=str(d["_id"]),
                endpoint_id=str(d["endpoint_id"]),
                status=d["status"],
            )
            for d in delivery_docs
        ],
    )


async def send_test_event(
    db: AsyncDatabase,
    *,
    endpoint_id: str,
    user_id: ObjectId,
    payload: SendTestEventRequest,
    settings: Settings | None = None,
) -> SendTestEventData:
    """Queue a synthetic test event and delivery for a specific active owned endpoint."""
    cfg = settings or get_settings()
    oid = require_object_id(
        endpoint_id, code="ENDPOINT_NOT_FOUND", message="The requested endpoint does not exist"
    )
    endpoint = await db[COLLECTION_ENDPOINTS].find_one({"_id": oid, "user_id": user_id})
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
    _validate_payload_and_key(payload.payload, metadata, None, cfg.max_event_payload_bytes)
    now = utc_now()
    event_doc: dict[str, Any] = {
        "user_id": user_id,
        "event_type": payload.event_type,
        "payload": payload.payload,
        "metadata": metadata,
        "idempotency_key": None,
        "request_hash": compute_request_hash(
            event_type=payload.event_type,
            payload=payload.payload,
            metadata=metadata,
        ),
        "is_test": True,
        "matched_endpoints": 1,
        "created_at": now,
    }
    event_res = await db[COLLECTION_EVENTS].insert_one(event_doc)
    deliveries = await create_queued_deliveries(
        db,
        user_id=user_id,
        event_id=event_res.inserted_id,
        event_type=payload.event_type,
        endpoints=[endpoint],
        max_attempts=cfg.default_delivery_max_attempts,
        is_test=True,
    )
    delivery_doc = deliveries[0]
    await asyncio.to_thread(enqueue_delivery_task, str(delivery_doc["_id"]))

    return SendTestEventData(
        event_id=str(event_res.inserted_id),
        delivery_id=str(delivery_doc["_id"]),
        status=delivery_doc["status"],
    )
