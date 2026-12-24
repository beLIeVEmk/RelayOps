"""Exponential backoff retry scheduling, DLQ transitions, and manual retry service."""

import asyncio
import random
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.core.constants import (
    ATTEMPT_STATUS_FAILED,
    COLLECTION_DELIVERIES,
    COLLECTION_DELIVERY_ATTEMPTS,
    DELIVERY_STATUS_DEAD,
    DELIVERY_STATUS_PROCESSING,
    DELIVERY_STATUS_QUEUED,
    DELIVERY_STATUS_RETRY_SCHEDULED,
)
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.schemas.delivery import ManualRetryData
from app.utils.datetime import utc_now
from app.utils.helpers import require_object_id


def calculate_backoff_seconds(
    attempt_number: int,
    *,
    base_delay: int = 5,
    jitter_ratio: float = 0.2,
) -> int:
    """Calculate exponential backoff delay in seconds with optional jitter."""
    raw_delay = base_delay * (2 ** max(0, attempt_number - 1))
    if jitter_ratio <= 0:
        return max(1, int(raw_delay))
    jittered = raw_delay * (1.0 + random.uniform(-jitter_ratio, jitter_ratio))
    return max(1, int(round(jittered)))


async def record_failed_attempt_and_schedule_retry(
    db: AsyncDatabase,
    *,
    delivery_doc: dict[str, Any],
    attempt_number: int,
    http_status: int | None,
    response_excerpt: str | None,
    error_message: str,
    duration_ms: int,
    settings: Settings,
    enqueue_fn: Callable[..., bool],
) -> dict[str, Any] | None:
    """Persist a failed attempt and either schedule an exponential retry or move to DLQ."""
    now = utc_now()
    await db[COLLECTION_DELIVERY_ATTEMPTS].insert_one(
        {
            "delivery_id": delivery_doc["_id"],
            "attempt_number": attempt_number,
            "status": ATTEMPT_STATUS_FAILED,
            "http_status": http_status,
            "response_body_excerpt": response_excerpt,
            "error": error_message,
            "duration_ms": duration_ms,
            "created_at": now,
        }
    )

    max_attempts = int(delivery_doc.get("max_attempts", settings.default_delivery_max_attempts))
    if attempt_number < max_attempts:
        delay_seconds = calculate_backoff_seconds(
            attempt_number,
            base_delay=settings.retry_base_delay_seconds,
            jitter_ratio=settings.retry_jitter_ratio,
        )
        next_retry_at = now + timedelta(seconds=delay_seconds)
        updated = await db[COLLECTION_DELIVERIES].find_one_and_update(
            {"_id": delivery_doc["_id"]},
            {
                "$set": {
                    "status": DELIVERY_STATUS_RETRY_SCHEDULED,
                    "attempt_count": attempt_number,
                    "next_retry_at": next_retry_at,
                    "lease_expires_at": None,
                    "last_http_status": http_status,
                    "last_error": error_message,
                    "last_latency_ms": duration_ms,
                    "updated_at": now,
                    "completed_at": None,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        await asyncio.to_thread(enqueue_fn, str(delivery_doc["_id"]), countdown=delay_seconds)
        return updated

    return await db[COLLECTION_DELIVERIES].find_one_and_update(
        {"_id": delivery_doc["_id"]},
        {
            "$set": {
                "status": DELIVERY_STATUS_DEAD,
                "attempt_count": attempt_number,
                "next_retry_at": None,
                "lease_expires_at": None,
                "last_http_status": http_status,
                "last_error": error_message,
                "last_latency_ms": duration_ms,
                "updated_at": now,
                "completed_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )


async def manual_retry_delivery(
    db: AsyncDatabase,
    *,
    delivery_id: str,
    user_id: ObjectId,
    settings: Settings | None = None,
    enqueue_fn: Callable[..., bool] | None = None,
) -> ManualRetryData:
    """Manually re-queue a failed or DLQ delivery while preserving prior attempt history."""
    from app.workers.delivery_worker import enqueue_delivery_task

    cfg = settings or get_settings()
    oid = require_object_id(
        delivery_id, code="DELIVERY_NOT_FOUND", message="The requested delivery does not exist"
    )
    collection = db[COLLECTION_DELIVERIES]
    existing = await collection.find_one({"_id": oid, "user_id": user_id})
    if existing is None:
        raise NotFoundException(
            message="The requested delivery does not exist",
            code="DELIVERY_NOT_FOUND",
        )

    current_status = existing["status"]
    if current_status == DELIVERY_STATUS_PROCESSING:
        raise ConflictException(
            message="Delivery is currently being processed and cannot be manually retried",
            code="DELIVERY_ALREADY_PROCESSING",
        )
    if current_status not in {DELIVERY_STATUS_DEAD, DELIVERY_STATUS_RETRY_SCHEDULED}:
        raise BadRequestException(
            message=f"Delivery in status '{current_status}' cannot be manually retried",
            code="INVALID_RETRY_STATE",
        )

    now = utc_now()
    new_max_attempts = int(existing.get("attempt_count", 0)) + cfg.default_delivery_max_attempts
    updated = await collection.find_one_and_update(
        {
            "_id": oid,
            "user_id": user_id,
            "status": {"$in": [DELIVERY_STATUS_DEAD, DELIVERY_STATUS_RETRY_SCHEDULED]},
        },
        {
            "$set": {
                "status": DELIVERY_STATUS_QUEUED,
                "max_attempts": new_max_attempts,
                "next_retry_at": None,
                "lease_expires_at": None,
                "completed_at": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise ConflictException(
            message="Delivery state changed concurrently; manual retry skipped",
            code="DELIVERY_RETRY_CONFLICT",
        )

    publisher = enqueue_fn or enqueue_delivery_task
    await asyncio.to_thread(publisher, str(updated["_id"]))

    return ManualRetryData(delivery_id=str(updated["_id"]), status=DELIVERY_STATUS_QUEUED)
