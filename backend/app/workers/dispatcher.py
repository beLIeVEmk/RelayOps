"""Periodic dispatcher for crash recovery, due retries, and orphaned queued jobs."""

import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.core.constants import (
    COLLECTION_DELIVERIES,
    DELIVERY_STATUS_PROCESSING,
    DELIVERY_STATUS_QUEUED,
    DELIVERY_STATUS_RETRY_SCHEDULED,
)
from app.database import db_manager
from app.utils.datetime import utc_now
from app.workers.celery_app import (
    celery_app,
    ensure_worker_loop_and_db,
    run_in_worker_loop,
)
from app.workers.delivery_worker import enqueue_delivery_task

logger = logging.getLogger("relayops.worker.dispatcher")


async def _claim_and_enqueue_matching(
    db: AsyncDatabase,
    *,
    query: dict[str, Any],
    update: dict[str, Any],
    enqueue_fn: Callable[..., bool],
    batch_size: int = 100,
) -> int:
    """Atomically transition matching deliveries to queued and enqueue them."""
    collection = db[COLLECTION_DELIVERIES]
    count = 0
    for _ in range(batch_size):
        doc = await collection.find_one_and_update(
            query,
            update,
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            break
        if enqueue_fn(str(doc["_id"])):
            count += 1
    return count


async def reconcile_deliveries(
    db: AsyncDatabase,
    *,
    settings: Settings | None = None,
    enqueue_fn: Callable[..., bool] | None = None,
    batch_size: int = 100,
) -> dict[str, int]:
    """Recover expired leases, enqueue due retries, and recover orphaned queued deliveries."""
    cfg = settings or get_settings()
    publisher = enqueue_fn or enqueue_delivery_task
    now = utc_now()
    orphan_cutoff = now - timedelta(seconds=cfg.queued_orphan_grace_seconds)

    recovered_leases = await _claim_and_enqueue_matching(
        db,
        query={
            "status": DELIVERY_STATUS_PROCESSING,
            "lease_expires_at": {"$lt": now},
        },
        update={
            "$set": {
                "status": DELIVERY_STATUS_QUEUED,
                "lease_expires_at": None,
                "updated_at": now,
            }
        },
        enqueue_fn=publisher,
        batch_size=batch_size,
    )

    dispatched_retries = await _claim_and_enqueue_matching(
        db,
        query={
            "status": DELIVERY_STATUS_RETRY_SCHEDULED,
            "next_retry_at": {"$lte": now},
        },
        update={
            "$set": {
                "status": DELIVERY_STATUS_QUEUED,
                "next_retry_at": None,
                "updated_at": now,
            }
        },
        enqueue_fn=publisher,
        batch_size=batch_size,
    )

    requeued_orphans = await _claim_and_enqueue_matching(
        db,
        query={
            "status": DELIVERY_STATUS_QUEUED,
            "updated_at": {"$lt": orphan_cutoff},
        },
        update={"$set": {"updated_at": now}},
        enqueue_fn=publisher,
        batch_size=batch_size,
    )

    summary = {
        "recovered_leases": recovered_leases,
        "dispatched_retries": dispatched_retries,
        "requeued_orphans": requeued_orphans,
    }
    if any(summary.values()):
        logger.info("Reconciled deliveries: %s", summary)
    return summary


@celery_app.task(name="reconcile_deliveries")
def reconcile_deliveries_task() -> dict[str, int]:
    """Celery Beat periodic task that reconciles stuck, due, or orphaned deliveries."""
    ensure_worker_loop_and_db()
    return run_in_worker_loop(
        reconcile_deliveries(
            db_manager.get_database(),
            settings=get_settings(),
        )
    )
