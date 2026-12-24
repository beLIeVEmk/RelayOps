"""Celery webhook delivery task and Redis enqueue helper."""

import logging
from typing import Any

from app.config import get_settings
from app.database import db_manager
from app.services.delivery_service import process_delivery
from app.workers.celery_app import (
    celery_app,
    ensure_worker_loop_and_db,
    run_in_worker_loop,
)

logger = logging.getLogger("relayops.worker.delivery")


@celery_app.task(name="deliver_webhook")
def deliver_webhook_task(delivery_id: str) -> None:
    """Execute one outbound webhook delivery attempt for delivery_id."""
    ensure_worker_loop_and_db()
    run_in_worker_loop(
        process_delivery(
            db_manager.get_database(),
            delivery_id=delivery_id,
            settings=get_settings(),
        )
    )


def enqueue_delivery_task(delivery_id: str, *, countdown: int | None = None) -> bool:
    """Push a delivery task onto Redis; return False without raising if broker fails."""
    try:
        kwargs: dict[str, Any] = {
            "args": [delivery_id],
            "retry": False,
            "retry_policy": {"max_retries": 0},
        }
        if countdown is not None and countdown > 0:
            kwargs["countdown"] = countdown
        deliver_webhook_task.apply_async(**kwargs)
        return True
    except Exception as exc:
        logger.warning(
            "Failed to enqueue delivery %s to Redis (%s); leaving queued in MongoDB",
            delivery_id,
            type(exc).__name__,
        )
        return False
