"""Celery application configuration, Beat schedule, and worker loop lifecycle."""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any, TypeVar

from celery import Celery
from celery.signals import worker_process_init, worker_process_shutdown

from app.config import get_settings
from app.database import db_manager

logger = logging.getLogger("relayops.celery")

settings = get_settings()

celery_app = Celery(
    "relayops",
    broker=settings.celery_broker_url,
    include=[
        "app.workers.delivery_worker",
        "app.workers.dispatcher",
        "app.workers.notification_worker",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_ignore_result=True,
    task_publish_retry=False,
    task_publish_retry_policy={"max_retries": 0},
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "socket_connect_timeout": 0.5,
        "socket_timeout": 1.0,
        "max_retries": 0,
    },
    beat_schedule={
        "reconcile-deliveries": {
            "task": "reconcile_deliveries",
            "schedule": float(settings.dispatcher_interval_seconds),
        }
    },
)

T = TypeVar("T")
_worker_loop: asyncio.AbstractEventLoop | None = None


def ensure_worker_loop_and_db() -> asyncio.AbstractEventLoop:
    """Create a worker-local event loop and connect MongoDB once per process."""
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_worker_loop)
        _worker_loop.run_until_complete(db_manager.connect(get_settings()))
    return _worker_loop


def run_in_worker_loop(coro: Coroutine[Any, Any, T]) -> T:
    """Execute an async coroutine on this worker process's persistent event loop."""
    loop = ensure_worker_loop_and_db()
    return loop.run_until_complete(coro)


@worker_process_init.connect
def on_worker_process_init(**_kwargs: Any) -> None:
    """Initialize this worker process's event loop and MongoDB connection pool."""
    ensure_worker_loop_and_db()
    logger.info("Worker process initialized MongoDB connection")


@worker_process_shutdown.connect
def on_worker_process_shutdown(**_kwargs: Any) -> None:
    """Close this worker process's MongoDB connection pool cleanly on exit."""
    global _worker_loop
    if _worker_loop is not None and not _worker_loop.is_closed():
        _worker_loop.run_until_complete(db_manager.close())
        _worker_loop.close()
        _worker_loop = None
        logger.info("Worker process closed MongoDB connection")
