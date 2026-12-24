"""Outbound webhook delivery execution and delivery history service."""

import json
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import httpx
from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.core.constants import (
    ATTEMPT_STATUS_SUCCESS,
    COLLECTION_DELIVERIES,
    COLLECTION_DELIVERY_ATTEMPTS,
    COLLECTION_ENDPOINTS,
    COLLECTION_EVENTS,
    DELIVERY_STATUS_DEAD,
    DELIVERY_STATUS_PROCESSING,
    DELIVERY_STATUS_QUEUED,
    DELIVERY_STATUS_RETRY_SCHEDULED,
    DELIVERY_STATUS_SUCCESS,
)
from app.core.exceptions import BadRequestException, NotFoundException
from app.core.signing import compute_hmac_signature, decrypt_secret
from app.core.url_security import validate_webhook_url
from app.schemas.delivery import (
    DeliveryAttemptData,
    DeliveryDetailData,
    DeliveryListItemData,
)
from app.services.incident_service import handle_endpoint_failure, handle_endpoint_recovery
from app.services.retry_service import record_failed_attempt_and_schedule_retry
from app.utils.datetime import ensure_utc, format_iso_utc, utc_now
from app.utils.helpers import parse_object_id, require_object_id, truncate_text
from app.utils.pagination import PaginationParams, build_pagination

logger = logging.getLogger("relayops.delivery")

UrlValidatorFn = Callable[..., Awaitable[str]]


def _select_signing_secret(
    endpoint_doc: dict[str, Any],
    delivery_doc: dict[str, Any],
    settings: Settings,
) -> str:
    """Decrypt the active secret, honoring the rotation grace window for prior queued work."""
    prev_encrypted = endpoint_doc.get("previous_signing_secret_encrypted")
    prev_expires_at = endpoint_doc.get("previous_secret_expires_at")
    rotated_at = endpoint_doc.get("secret_rotated_at")

    if prev_encrypted and prev_expires_at and rotated_at:
        if (
            ensure_utc(delivery_doc["created_at"]) < ensure_utc(rotated_at)
            and ensure_utc(prev_expires_at) > utc_now()
        ):
            return decrypt_secret(prev_encrypted, settings=settings)

    return decrypt_secret(endpoint_doc["signing_secret_encrypted"], settings=settings)


async def process_delivery(
    db: AsyncDatabase,
    *,
    delivery_id: str,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
    url_validator: UrlValidatorFn | None = None,
    enqueue_fn: Callable[..., bool] | None = None,
) -> dict[str, Any] | None:
    """Atomically claim a delivery, send signed HTTP POST, record attempt, and transition state."""
    from app.workers.delivery_worker import enqueue_delivery_task

    cfg = settings or get_settings()
    publisher = enqueue_fn or enqueue_delivery_task
    oid = parse_object_id(delivery_id)
    if oid is None:
        return None

    now = utc_now()
    delivery_doc = await db[COLLECTION_DELIVERIES].find_one_and_update(
        {
            "_id": oid,
            "status": {"$in": [DELIVERY_STATUS_QUEUED, DELIVERY_STATUS_RETRY_SCHEDULED]},
        },
        {
            "$set": {
                "status": DELIVERY_STATUS_PROCESSING,
                "lease_expires_at": now + timedelta(seconds=cfg.delivery_lease_seconds),
                "next_retry_at": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if delivery_doc is None:
        logger.info("Skipping delivery %s (already claimed, completed, or missing)", delivery_id)
        return None

    attempt_number = int(delivery_doc.get("attempt_count", 0)) + 1
    event_doc = await db[COLLECTION_EVENTS].find_one({"_id": delivery_doc["event_id"]})
    endpoint_doc = await db[COLLECTION_ENDPOINTS].find_one({"_id": delivery_doc["endpoint_id"]})

    async def _fail_and_track(
        *,
        http_status: int | None,
        response_excerpt: str | None,
        error_message: str,
        duration_ms: int,
    ) -> dict[str, Any] | None:
        updated = await record_failed_attempt_and_schedule_retry(
            db,
            delivery_doc=delivery_doc,
            attempt_number=attempt_number,
            http_status=http_status,
            response_excerpt=response_excerpt,
            error_message=error_message,
            duration_ms=duration_ms,
            settings=cfg,
            enqueue_fn=publisher,
        )
        if endpoint_doc is not None:
            try:
                await handle_endpoint_failure(
                    db,
                    endpoint_doc=endpoint_doc,
                    delivery_id=delivery_doc["_id"],
                    event_type=delivery_doc["event_type"],
                    error_message=error_message,
                    moved_to_dlq=bool(updated and updated["status"] == DELIVERY_STATUS_DEAD),
                    settings=cfg,
                )
            except Exception as exc:
                logger.warning("Incident/notification failure handling error: %s", exc)
        return updated

    if event_doc is None or endpoint_doc is None:
        return await _fail_and_track(
            http_status=None,
            response_excerpt=None,
            error_message="Associated event or endpoint record not found",
            duration_ms=0,
        )

    validator = url_validator or validate_webhook_url
    try:
        validated_url = await validator(
            delivery_doc["target_url_snapshot"], settings=cfg, require_dns=True
        )
    except BadRequestException as exc:
        return await _fail_and_track(
            http_status=None,
            response_excerpt=None,
            error_message=exc.message,
            duration_ms=0,
        )

    body_bytes = json.dumps(
        {
            "event_id": str(event_doc["_id"]),
            "event_type": event_doc["event_type"],
            "created_at": format_iso_utc(event_doc["created_at"]),
            "data": event_doc["payload"],
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    signing_secret = _select_signing_secret(endpoint_doc, delivery_doc, cfg)
    headers = {
        "Content-Type": "application/json",
        "X-RelayOps-Event": event_doc["event_type"],
        "X-RelayOps-Delivery": str(delivery_doc["_id"]),
        "X-RelayOps-Signature": compute_hmac_signature(body_bytes, signing_secret),
    }

    start = time.perf_counter()
    try:
        if http_client is not None:
            response = await http_client.post(
                validated_url,
                content=body_bytes,
                headers=headers,
                timeout=cfg.webhook_request_timeout_seconds,
                follow_redirects=False,
            )
        else:
            async with httpx.AsyncClient(
                follow_redirects=False,
                timeout=cfg.webhook_request_timeout_seconds,
            ) as client:
                response = await client.post(validated_url, content=body_bytes, headers=headers)
        duration_ms = max(0, int(round((time.perf_counter() - start) * 1000)))
    except httpx.TimeoutException:
        duration_ms = max(0, int(round((time.perf_counter() - start) * 1000)))
        return await _fail_and_track(
            http_status=None,
            response_excerpt=None,
            error_message=f"Request timed out after {cfg.webhook_request_timeout_seconds}s",
            duration_ms=duration_ms,
        )
    except httpx.RequestError as exc:
        duration_ms = max(0, int(round((time.perf_counter() - start) * 1000)))
        return await _fail_and_track(
            http_status=None,
            response_excerpt=None,
            error_message=f"HTTP request error: {type(exc).__name__}",
            duration_ms=duration_ms,
        )

    excerpt = truncate_text(response.text, cfg.max_response_excerpt_chars)
    if 200 <= response.status_code < 300:
        finished_at = utc_now()
        await db[COLLECTION_DELIVERY_ATTEMPTS].insert_one(
            {
                "delivery_id": delivery_doc["_id"],
                "attempt_number": attempt_number,
                "status": ATTEMPT_STATUS_SUCCESS,
                "http_status": response.status_code,
                "response_body_excerpt": excerpt,
                "error": None,
                "duration_ms": duration_ms,
                "created_at": finished_at,
            }
        )
        updated_delivery = await db[COLLECTION_DELIVERIES].find_one_and_update(
            {"_id": delivery_doc["_id"]},
            {
                "$set": {
                    "status": DELIVERY_STATUS_SUCCESS,
                    "attempt_count": attempt_number,
                    "next_retry_at": None,
                    "lease_expires_at": None,
                    "last_http_status": response.status_code,
                    "last_error": None,
                    "last_latency_ms": duration_ms,
                    "updated_at": finished_at,
                    "completed_at": finished_at,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        try:
            await handle_endpoint_recovery(db, endpoint_doc=endpoint_doc)
        except Exception as exc:
            logger.warning("Endpoint recovery handling error: %s", exc)
        return updated_delivery

    reason = response.reason_phrase or f"HTTP {response.status_code}"
    return await _fail_and_track(
        http_status=response.status_code,
        response_excerpt=excerpt,
        error_message=f"HTTP {response.status_code} {reason}".strip(),
        duration_ms=duration_ms,
    )


async def list_user_deliveries(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    pagination: PaginationParams,
    status_filter: str | None = None,
    endpoint_id: str | None = None,
    event_type: str | None = None,
) -> tuple[list[DeliveryListItemData], dict[str, int]]:
    """Return paginated delivery records belonging to the authenticated user."""
    query: dict[str, Any] = {"user_id": user_id}
    if status_filter and status_filter.strip():
        query["status"] = status_filter.strip()
    if endpoint_id and endpoint_id.strip():
        ep_oid = parse_object_id(endpoint_id.strip())
        if ep_oid is None:
            return [], build_pagination(pagination.page, pagination.limit, 0)
        query["endpoint_id"] = ep_oid
    if event_type and event_type.strip():
        query["event_type"] = event_type.strip()

    collection = db[COLLECTION_DELIVERIES]
    total = await collection.count_documents(query)
    docs = await (
        collection.find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(pagination.skip)
        .limit(pagination.limit)
        .to_list(length=pagination.limit)
    )
    items = [
        DeliveryListItemData(
            delivery_id=str(doc["_id"]),
            event_id=str(doc["event_id"]),
            endpoint_id=str(doc["endpoint_id"]),
            event_type=doc["event_type"],
            status=doc["status"],
            attempt_count=doc["attempt_count"],
            next_retry_at=(
                format_iso_utc(doc["next_retry_at"]) if doc.get("next_retry_at") else None
            ),
            created_at=format_iso_utc(doc["created_at"]),
        )
        for doc in docs
    ]
    return items, build_pagination(pagination.page, pagination.limit, total)


async def get_user_delivery_detail(
    db: AsyncDatabase,
    *,
    delivery_id: str,
    user_id: ObjectId,
) -> DeliveryDetailData:
    """Return delivery details and ordered attempt history for the owner."""
    oid = require_object_id(
        delivery_id, code="DELIVERY_NOT_FOUND", message="The requested delivery does not exist"
    )
    doc = await db[COLLECTION_DELIVERIES].find_one({"_id": oid, "user_id": user_id})
    if doc is None:
        raise NotFoundException(
            message="The requested delivery does not exist",
            code="DELIVERY_NOT_FOUND",
        )

    attempt_docs = await (
        db[COLLECTION_DELIVERY_ATTEMPTS]
        .find({"delivery_id": oid})
        .sort([("attempt_number", ASCENDING), ("_id", ASCENDING)])
        .to_list(length=None)
    )
    return DeliveryDetailData(
        delivery_id=str(doc["_id"]),
        event_id=str(doc["event_id"]),
        endpoint_id=str(doc["endpoint_id"]),
        status=doc["status"],
        attempt_count=doc["attempt_count"],
        attempts=[
            DeliveryAttemptData(
                attempt_number=a["attempt_number"],
                status=a["status"],
                http_status=a.get("http_status"),
                error=a.get("error"),
                duration_ms=a["duration_ms"],
                created_at=format_iso_utc(a["created_at"]),
            )
            for a in attempt_docs
        ],
        next_retry_at=(
            format_iso_utc(doc["next_retry_at"]) if doc.get("next_retry_at") else None
        ),
    )
