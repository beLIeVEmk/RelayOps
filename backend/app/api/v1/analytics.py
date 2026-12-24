"""Analytics API routes."""

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.database import get_db
from app.dependencies import get_current_user
from app.services.analytics_service import get_delivery_trends, get_overview_analytics
from app.utils.response import success_response

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "/overview",
    status_code=status.HTTP_200_OK,
    summary="Get dashboard delivery and incident overview analytics",
)
async def get_overview_route(
    period: str = Query(default="24h"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return aggregate delivery, latency, endpoint, and incident metrics."""
    overview = await get_overview_analytics(
        db, user_id=current_user["_id"], period=period
    )
    return success_response(data=overview.model_dump())


@router.get(
    "/delivery-trends",
    status_code=status.HTTP_200_OK,
    summary="Get time-bucketed delivery success and failure trends",
)
async def get_delivery_trends_route(
    period: str = Query(default="7d"),
    interval: str = Query(default="1d"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return time-series counts of successful and failed deliveries."""
    trends = await get_delivery_trends(
        db, user_id=current_user["_id"], period=period, interval=interval
    )
    return success_response(data=[point.model_dump() for point in trends])
