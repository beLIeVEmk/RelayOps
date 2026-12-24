"""Celery notification worker task and enqueue helper."""

import logging

from app.config import get_settings
from app.database import db_manager
from app.services.email_service import process_notification
from app.workers.celery_app import (
    celery_app,
    ensure_worker_loop_and_db,
    run_in_worker_loop,
)

logger = logging.getLogger("relayops.worker.notification")


@celery_app.task(name="send_notification_email")
def send_notification_task(notification_id: str) -> None:
    """Execute one asynchronous email notification delivery."""
    ensure_worker_loop_and_db()
    run_in_worker_loop(
        process_notification(
            db_manager.get_database(),
            notification_id=notification_id,
            settings=get_settings(),
        )
    )


def enqueue_notification_task(notification_id: str) -> bool:
    """Push an email notification task onto Redis; fail open without blocking."""
    try:
        send_notification_task.apply_async(
            args=[notification_id],
            retry=False,
            retry_policy={"max_retries": 0},
        )
        return True
    except Exception as exc:
        logger.warning(
            "Failed to enqueue notification %s to Redis (%s)",
            notification_id,
            type(exc).__name__,
        )
        return False
