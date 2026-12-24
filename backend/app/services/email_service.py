"""Email notification delivery, preference management, and deduplication service."""

import asyncio
import logging
import smtplib
from collections.abc import Awaitable, Callable
from email.message import EmailMessage
from typing import Any

import httpx
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.config import Settings, get_settings
from app.core.constants import (
    COLLECTION_NOTIFICATION_LOGS,
    COLLECTION_USERS,
    DEFAULT_NOTIFICATION_PREFERENCES,
    NOTIFICATION_STATUS_FAILED,
    NOTIFICATION_STATUS_PENDING,
    NOTIFICATION_STATUS_SENT,
    NOTIFICATION_TYPE_DLQ,
    NOTIFICATION_TYPE_FAILURE,
    NOTIFICATION_TYPE_RECOVERY,
)
from app.core.exceptions import BadRequestException
from app.schemas.settings import (
    NotificationPreferencesData,
    NotificationSettingsData,
    UpdateNotificationSettingsRequest,
)
from app.utils.datetime import utc_now
from app.utils.helpers import parse_object_id

logger = logging.getLogger("relayops.email")

EmailSenderFn = Callable[[str, str, str, Settings], Awaitable[str]]

_PREFERENCE_BY_TYPE = {
    NOTIFICATION_TYPE_FAILURE: "failure_alerts",
    NOTIFICATION_TYPE_DLQ: "dlq_alerts",
    NOTIFICATION_TYPE_RECOVERY: "recovery_alerts",
}


async def send_email_via_provider(
    recipient: str,
    subject: str,
    body: str,
    settings: Settings,
) -> str:
    """Deliver an email via Resend API, SMTP, or development console fallback."""
    provider = settings.email_provider.lower()
    if provider == "resend" and settings.resend_api_key:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {settings.resend_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": settings.email_from,
                    "to": [recipient],
                    "subject": subject,
                    "text": body,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return str(data.get("id", "resend-sent"))

    if provider == "smtp":
        msg = EmailMessage()
        msg["From"] = settings.email_from
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.set_content(body)

        def _smtp_send() -> None:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                if settings.smtp_use_tls:
                    smtp.starttls()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(msg)

        await asyncio.to_thread(_smtp_send)
        return "smtp-sent"

    logger.info("Simulated email send to %s: %s", recipient, subject)
    return "dev-console-sent"


async def queue_notification_email(
    db: AsyncDatabase,
    *,
    user_doc: dict[str, Any],
    notification_type: str,
    subject: str,
    body: str,
    incident_id: ObjectId | None = None,
    delivery_id: ObjectId | None = None,
    enqueue_fn: Callable[[str], bool] | None = None,
) -> str | None:
    """Persist a deduplicated notification log if enabled and enqueue background send."""
    from app.workers.notification_worker import enqueue_notification_task

    prefs = user_doc.get("notification_preferences") or DEFAULT_NOTIFICATION_PREFERENCES
    pref_key = _PREFERENCE_BY_TYPE.get(notification_type)
    if pref_key and not prefs.get(pref_key, True):
        return None

    document: dict[str, Any] = {
        "user_id": user_doc["_id"],
        "incident_id": incident_id,
        "delivery_id": delivery_id,
        "type": notification_type,
        "recipient": user_doc["email"],
        "subject": subject,
        "body": body,
        "status": NOTIFICATION_STATUS_PENDING,
        "provider_message_id": None,
        "error": None,
        "created_at": utc_now(),
    }
    try:
        result = await db[COLLECTION_NOTIFICATION_LOGS].insert_one(document)
    except DuplicateKeyError:
        logger.info(
            "Skipping duplicate %s notification (incident=%s, delivery=%s)",
            notification_type,
            incident_id,
            delivery_id,
        )
        return None

    notif_id = str(result.inserted_id)
    publisher = enqueue_fn or enqueue_notification_task
    await asyncio.to_thread(publisher, notif_id)
    return notif_id


async def process_notification(
    db: AsyncDatabase,
    *,
    notification_id: str,
    settings: Settings | None = None,
    sender_fn: EmailSenderFn | None = None,
) -> dict[str, Any] | None:
    """Send a pending notification log and record provider result or error."""
    oid = parse_object_id(notification_id)
    if oid is None:
        return None

    collection = db[COLLECTION_NOTIFICATION_LOGS]
    log_doc = await collection.find_one({"_id": oid, "status": NOTIFICATION_STATUS_PENDING})
    if log_doc is None:
        return None

    cfg = settings or get_settings()
    sender = sender_fn or send_email_via_provider
    try:
        provider_id = await sender(
            log_doc["recipient"],
            log_doc["subject"],
            log_doc["body"],
            cfg,
        )
        return await collection.find_one_and_update(
            {"_id": oid},
            {
                "$set": {
                    "status": NOTIFICATION_STATUS_SENT,
                    "provider_message_id": provider_id,
                    "error": None,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
    except Exception as exc:
        logger.warning("Email send failed for notification %s: %s", notification_id, exc)
        return await collection.find_one_and_update(
            {"_id": oid},
            {
                "$set": {
                    "status": NOTIFICATION_STATUS_FAILED,
                    "error": f"{type(exc).__name__}: {exc}"[:500],
                }
            },
            return_document=ReturnDocument.AFTER,
        )


def get_user_notification_settings(user_doc: dict[str, Any]) -> NotificationSettingsData:
    """Build current user's notification settings payload."""
    prefs = user_doc.get("notification_preferences") or DEFAULT_NOTIFICATION_PREFERENCES
    return NotificationSettingsData(
        email=user_doc["email"],
        failure_alerts=bool(prefs.get("failure_alerts", True)),
        dlq_alerts=bool(prefs.get("dlq_alerts", True)),
        recovery_alerts=bool(prefs.get("recovery_alerts", True)),
    )


async def update_user_notification_settings(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    payload: UpdateNotificationSettingsRequest,
) -> NotificationPreferencesData:
    """Partially update a user's notification alert preferences."""
    updates: dict[str, Any] = {}
    if payload.failure_alerts is not None:
        updates["notification_preferences.failure_alerts"] = payload.failure_alerts
    if payload.dlq_alerts is not None:
        updates["notification_preferences.dlq_alerts"] = payload.dlq_alerts
    if payload.recovery_alerts is not None:
        updates["notification_preferences.recovery_alerts"] = payload.recovery_alerts

    if not updates:
        raise BadRequestException(
            message="At least one notification preference must be provided",
            code="EMPTY_UPDATE",
        )

    updates["updated_at"] = utc_now()
    updated_user = await db[COLLECTION_USERS].find_one_and_update(
        {"_id": user_id},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    prefs = (updated_user or {}).get("notification_preferences") or DEFAULT_NOTIFICATION_PREFERENCES
    return NotificationPreferencesData(
        failure_alerts=bool(prefs.get("failure_alerts", True)),
        dlq_alerts=bool(prefs.get("dlq_alerts", True)),
        recovery_alerts=bool(prefs.get("recovery_alerts", True)),
    )
