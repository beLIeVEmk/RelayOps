"""Endpoint health tracking, incident creation/resolution, and alert triggers."""

import logging
from collections.abc import Callable
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.config import Settings, get_settings
from app.core.constants import (
    COLLECTION_ENDPOINTS,
    COLLECTION_INCIDENTS,
    COLLECTION_USERS,
    ENDPOINT_HEALTH_DEGRADED,
    ENDPOINT_HEALTH_HEALTHY,
    ENDPOINT_HEALTH_UNHEALTHY,
    INCIDENT_STATUS_OPEN,
    INCIDENT_STATUS_RESOLVED,
    NOTIFICATION_TYPE_DLQ,
    NOTIFICATION_TYPE_FAILURE,
    NOTIFICATION_TYPE_RECOVERY,
)
from app.core.exceptions import ConflictException, NotFoundException
from app.schemas.incident import (
    IncidentDetailData,
    IncidentListItemData,
    ResolveIncidentData,
)
from app.services.email_service import queue_notification_email
from app.utils.datetime import format_iso_utc, utc_now
from app.utils.helpers import require_object_id
from app.utils.pagination import PaginationParams, build_pagination

logger = logging.getLogger("relayops.incident")


async def handle_endpoint_failure(
    db: AsyncDatabase,
    *,
    endpoint_doc: dict[str, Any],
    delivery_id: ObjectId,
    event_type: str,
    error_message: str,
    moved_to_dlq: bool,
    settings: Settings | None = None,
    enqueue_notification_fn: Callable[[str], bool] | None = None,
) -> None:
    """Update endpoint health, open/update incidents above threshold, and queue alerts."""
    cfg = settings or get_settings()
    endpoints = db[COLLECTION_ENDPOINTS]
    updated_ep = await endpoints.find_one_and_update(
        {"_id": endpoint_doc["_id"]},
        {"$inc": {"consecutive_failures": 1}, "$set": {"updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if updated_ep is None:
        return

    failures = int(updated_ep.get("consecutive_failures", 1))
    health = ENDPOINT_HEALTH_HEALTHY
    if failures >= cfg.incident_failure_threshold:
        health = ENDPOINT_HEALTH_UNHEALTHY
    elif failures >= cfg.endpoint_degraded_threshold:
        health = ENDPOINT_HEALTH_DEGRADED

    if health != updated_ep.get("health_status"):
        await endpoints.update_one(
            {"_id": endpoint_doc["_id"]},
            {"$set": {"health_status": health, "updated_at": utc_now()}},
        )

    user_doc = await db[COLLECTION_USERS].find_one({"_id": endpoint_doc["user_id"]})
    incident_doc: dict[str, Any] | None = None
    newly_opened = False

    if failures >= cfg.incident_failure_threshold:
        incidents = db[COLLECTION_INCIDENTS]
        now = utc_now()
        new_incident = {
            "user_id": endpoint_doc["user_id"],
            "endpoint_id": endpoint_doc["_id"],
            "title": "Repeated webhook delivery failures",
            "status": INCIDENT_STATUS_OPEN,
            "failure_count": failures,
            "last_error": error_message,
            "created_at": now,
            "resolved_at": None,
        }
        try:
            res = await incidents.insert_one(new_incident)
            new_incident["_id"] = res.inserted_id
            incident_doc = new_incident
            newly_opened = True
        except DuplicateKeyError:
            incident_doc = await incidents.find_one_and_update(
                {"endpoint_id": endpoint_doc["_id"], "status": INCIDENT_STATUS_OPEN},
                {"$set": {"failure_count": failures, "last_error": error_message}},
                return_document=ReturnDocument.AFTER,
            )

    if user_doc is None:
        return

    if newly_opened and incident_doc is not None:
        subject = "RelayOps - Webhook Failure Alert"
        body = (
            f"Hello {user_doc['name']},\n\n"
            f"Your webhook endpoint has encountered repeated failures.\n\n"
            f"Endpoint: {endpoint_doc['url']}\n"
            f"Event: {event_type}\n"
            f"Failure count: {failures}\n"
            f"Latest error: {error_message}\n\n"
            f"Regards,\nRelayOps"
        )
        await queue_notification_email(
            db,
            user_doc=user_doc,
            notification_type=NOTIFICATION_TYPE_FAILURE,
            subject=subject,
            body=body,
            incident_id=incident_doc["_id"],
            enqueue_fn=enqueue_notification_fn,
        )

    if moved_to_dlq:
        subject = "RelayOps - Delivery Moved to Dead Letter Queue"
        body = (
            f"Hello {user_doc['name']},\n\n"
            f"A webhook delivery has exhausted all automatic retry attempts and moved to the DLQ.\n\n"
            f"Endpoint: {endpoint_doc['url']}\n"
            f"Event: {event_type}\n"
            f"Delivery ID: {delivery_id}\n"
            f"Latest error: {error_message}\n\n"
            f"Please inspect the delivery and retry manually from RelayOps.\n\n"
            f"Regards,\nRelayOps"
        )
        await queue_notification_email(
            db,
            user_doc=user_doc,
            notification_type=NOTIFICATION_TYPE_DLQ,
            subject=subject,
            body=body,
            delivery_id=delivery_id,
            enqueue_fn=enqueue_notification_fn,
        )


async def handle_endpoint_recovery(
    db: AsyncDatabase,
    *,
    endpoint_doc: dict[str, Any],
    enqueue_notification_fn: Callable[[str], bool] | None = None,
) -> None:
    """Reset consecutive failures, mark endpoint healthy, and auto-resolve open incidents."""
    now = utc_now()
    await db[COLLECTION_ENDPOINTS].update_one(
        {"_id": endpoint_doc["_id"]},
        {
            "$set": {
                "consecutive_failures": 0,
                "health_status": ENDPOINT_HEALTH_HEALTHY,
                "updated_at": now,
            }
        },
    )

    resolved_incident = await db[COLLECTION_INCIDENTS].find_one_and_update(
        {"endpoint_id": endpoint_doc["_id"], "status": INCIDENT_STATUS_OPEN},
        {"$set": {"status": INCIDENT_STATUS_RESOLVED, "resolved_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if resolved_incident is None:
        return

    user_doc = await db[COLLECTION_USERS].find_one({"_id": endpoint_doc["user_id"]})
    if user_doc is None:
        return

    subject = "RelayOps - Endpoint Recovered"
    body = (
        f"Hello {user_doc['name']},\n\n"
        f"Your webhook endpoint has recovered and is healthy again.\n\n"
        f"Endpoint: {endpoint_doc['url']}\n"
        f"Incident ID: {resolved_incident['_id']}\n"
        f"Resolved at: {format_iso_utc(now)}\n\n"
        f"Regards,\nRelayOps"
    )
    await queue_notification_email(
        db,
        user_doc=user_doc,
        notification_type=NOTIFICATION_TYPE_RECOVERY,
        subject=subject,
        body=body,
        incident_id=resolved_incident["_id"],
        enqueue_fn=enqueue_notification_fn,
    )


async def list_user_incidents(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    pagination: PaginationParams,
    status_filter: str | None = None,
) -> tuple[list[IncidentListItemData], dict[str, int]]:
    """Return paginated incidents owned by the user enriched with endpoint names."""
    query: dict[str, Any] = {"user_id": user_id}
    if status_filter and status_filter.strip():
        query["status"] = status_filter.strip()

    collection = db[COLLECTION_INCIDENTS]
    total = await collection.count_documents(query)
    docs = await (
        collection.find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(pagination.skip)
        .limit(pagination.limit)
        .to_list(length=pagination.limit)
    )

    endpoint_ids = list({doc["endpoint_id"] for doc in docs})
    endpoint_names: dict[ObjectId, str] = {}
    if endpoint_ids:
        ep_docs = await (
            db[COLLECTION_ENDPOINTS]
            .find({"_id": {"$in": endpoint_ids}}, {"_id": 1, "name": 1})
            .to_list(length=len(endpoint_ids))
        )
        endpoint_names = {ep["_id"]: ep["name"] for ep in ep_docs}

    items = [
        IncidentListItemData(
            incident_id=str(doc["_id"]),
            endpoint_id=str(doc["endpoint_id"]),
            endpoint_name=endpoint_names.get(doc["endpoint_id"], "Unknown Endpoint"),
            title=doc["title"],
            status=doc["status"],
            failure_count=doc["failure_count"],
            created_at=format_iso_utc(doc["created_at"]),
        )
        for doc in docs
    ]
    return items, build_pagination(pagination.page, pagination.limit, total)


async def get_user_incident_detail(
    db: AsyncDatabase,
    *,
    incident_id: str,
    user_id: ObjectId,
) -> IncidentDetailData:
    """Return full details for one incident owned by the user."""
    oid = require_object_id(
        incident_id, code="INCIDENT_NOT_FOUND", message="The requested incident does not exist"
    )
    doc = await db[COLLECTION_INCIDENTS].find_one({"_id": oid, "user_id": user_id})
    if doc is None:
        raise NotFoundException(
            message="The requested incident does not exist",
            code="INCIDENT_NOT_FOUND",
        )
    return IncidentDetailData(
        incident_id=str(doc["_id"]),
        endpoint_id=str(doc["endpoint_id"]),
        title=doc["title"],
        status=doc["status"],
        failure_count=doc["failure_count"],
        last_error=doc.get("last_error"),
        created_at=format_iso_utc(doc["created_at"]),
        resolved_at=format_iso_utc(doc["resolved_at"]) if doc.get("resolved_at") else None,
    )


async def resolve_user_incident(
    db: AsyncDatabase,
    *,
    incident_id: str,
    user_id: ObjectId,
) -> ResolveIncidentData:
    """Manually mark an open incident resolved without altering queued deliveries."""
    oid = require_object_id(
        incident_id, code="INCIDENT_NOT_FOUND", message="The requested incident does not exist"
    )
    collection = db[COLLECTION_INCIDENTS]
    existing = await collection.find_one({"_id": oid, "user_id": user_id})
    if existing is None:
        raise NotFoundException(
            message="The requested incident does not exist",
            code="INCIDENT_NOT_FOUND",
        )
    if existing["status"] == INCIDENT_STATUS_RESOLVED:
        raise ConflictException(
            message="Incident is already resolved",
            code="INCIDENT_ALREADY_RESOLVED",
        )

    now = utc_now()
    updated = await collection.find_one_and_update(
        {"_id": oid, "user_id": user_id, "status": INCIDENT_STATUS_OPEN},
        {"$set": {"status": INCIDENT_STATUS_RESOLVED, "resolved_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise ConflictException(
            message="Incident is already resolved",
            code="INCIDENT_ALREADY_RESOLVED",
        )
    return ResolveIncidentData(
        incident_id=str(updated["_id"]),
        status=updated["status"],
        resolved_at=format_iso_utc(updated["resolved_at"]),
    )
