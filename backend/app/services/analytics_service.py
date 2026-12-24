"""MongoDB aggregation analytics service for overview and time-series metrics."""

from datetime import datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import (
    COLLECTION_DELIVERIES,
    COLLECTION_ENDPOINTS,
    COLLECTION_EVENTS,
    COLLECTION_INCIDENTS,
    DELIVERY_STATUS_DEAD,
    DELIVERY_STATUS_PROCESSING,
    DELIVERY_STATUS_QUEUED,
    DELIVERY_STATUS_RETRY_SCHEDULED,
    DELIVERY_STATUS_SUCCESS,
    INCIDENT_STATUS_OPEN,
)
from app.core.exceptions import BadRequestException
from app.schemas.analytics import AnalyticsOverviewData, DeliveryTrendPointData
from app.utils.datetime import utc_now

_PERIOD_DELTAS = {
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}

_INTERVAL_FORMATS = {
    "1d": "%Y-%m-%d",
    "1h": "%Y-%m-%dT%H:00Z",
}


def _resolve_period_start(period: str) -> datetime:
    delta = _PERIOD_DELTAS.get(period)
    if delta is None:
        raise BadRequestException(
            message="Unsupported period. Allowed values: 24h, 7d, 30d",
            code="INVALID_PERIOD",
        )
    return utc_now() - delta


async def get_overview_analytics(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    period: str = "24h",
) -> AnalyticsOverviewData:
    """Calculate overview metrics via MongoDB queries and aggregation pipelines."""
    start_dt = _resolve_period_start(period)
    non_test_filter = {"user_id": user_id, "is_test": {"$ne": True}, "created_at": {"$gte": start_dt}}

    total_events = await db[COLLECTION_EVENTS].count_documents(non_test_filter)
    open_incidents = await db[COLLECTION_INCIDENTS].count_documents(
        {"user_id": user_id, "status": INCIDENT_STATUS_OPEN}
    )
    active_endpoints = await db[COLLECTION_ENDPOINTS].count_documents(
        {"user_id": user_id, "active": True}
    )

    pipeline: list[dict[str, Any]] = [
        {"$match": non_test_filter},
        {
            "$group": {
                "_id": None,
                "total_deliveries": {"$sum": 1},
                "successful_deliveries": {
                    "$sum": {"$cond": [{"$eq": ["$status", DELIVERY_STATUS_SUCCESS]}, 1, 0]}
                },
                "failed_deliveries": {
                    "$sum": {"$cond": [{"$eq": ["$status", DELIVERY_STATUS_DEAD]}, 1, 0]}
                },
                "pending_deliveries": {
                    "$sum": {
                        "$cond": [
                            {
                                "$in": [
                                    "$status",
                                    [
                                        DELIVERY_STATUS_QUEUED,
                                        DELIVERY_STATUS_PROCESSING,
                                        DELIVERY_STATUS_RETRY_SCHEDULED,
                                    ],
                                ]
                            },
                            1,
                            0,
                        ]
                    }
                },
                "avg_latency_ms": {"$avg": "$last_latency_ms"},
            }
        },
    ]

    agg_cursor = await db[COLLECTION_DELIVERIES].aggregate(pipeline)
    agg_docs = await agg_cursor.to_list(length=1)
    stats = agg_docs[0] if agg_docs else {}

    total_deliveries = int(stats.get("total_deliveries", 0))
    successful = int(stats.get("successful_deliveries", 0))
    failed = int(stats.get("failed_deliveries", 0))
    pending = int(stats.get("pending_deliveries", 0))
    terminal = successful + failed
    success_rate = round((successful / terminal) * 100, 2) if terminal > 0 else 0.0
    avg_latency = int(round(stats["avg_latency_ms"])) if stats.get("avg_latency_ms") is not None else 0

    return AnalyticsOverviewData(
        total_events=total_events,
        total_deliveries=total_deliveries,
        successful_deliveries=successful,
        failed_deliveries=failed,
        pending_deliveries=pending,
        success_rate=success_rate,
        average_latency_ms=avg_latency,
        open_incidents=open_incidents,
        active_endpoints=active_endpoints,
    )


async def get_delivery_trends(
    db: AsyncDatabase,
    *,
    user_id: ObjectId,
    period: str = "7d",
    interval: str = "1d",
) -> list[DeliveryTrendPointData]:
    """Return time-bucketed delivery success/failure trends using MongoDB aggregation."""
    start_dt = _resolve_period_start(period)
    date_format = _INTERVAL_FORMATS.get(interval)
    if date_format is None:
        raise BadRequestException(
            message="Unsupported interval. Allowed values: 1d, 1h",
            code="INVALID_INTERVAL",
        )

    pipeline: list[dict[str, Any]] = [
        {
            "$match": {
                "user_id": user_id,
                "is_test": {"$ne": True},
                "created_at": {"$gte": start_dt},
                "status": {"$in": [DELIVERY_STATUS_SUCCESS, DELIVERY_STATUS_DEAD]},
            }
        },
        {
            "$group": {
                "_id": {
                    "$dateToString": {
                        "format": date_format,
                        "date": "$created_at",
                        "timezone": "UTC",
                    }
                },
                "successful": {
                    "$sum": {"$cond": [{"$eq": ["$status", DELIVERY_STATUS_SUCCESS]}, 1, 0]}
                },
                "failed": {
                    "$sum": {"$cond": [{"$eq": ["$status", DELIVERY_STATUS_DEAD]}, 1, 0]}
                },
            }
        },
        {"$sort": {"_id": 1}},
    ]

    agg_cursor = await db[COLLECTION_DELIVERIES].aggregate(pipeline)
    rows = await agg_cursor.to_list(length=None)
    return [
        DeliveryTrendPointData(
            date=row["_id"],
            successful=int(row["successful"]),
            failed=int(row["failed"]),
        )
        for row in rows
    ]
