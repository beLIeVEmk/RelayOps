"""Delivery inspection and attempt history API routes."""

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.services.delivery_service import get_user_delivery_detail, list_user_deliveries
from app.services.retry_service import manual_retry_delivery
from app.utils.pagination import PaginationParams
from app.utils.response import success_response

router = APIRouter(prefix="/deliveries", tags=["Deliveries"])


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List webhook deliveries",
)
async def list_deliveries_route(
    pagination: PaginationParams = Depends(),
    status_filter: str | None = Query(default=None, alias="status"),
    endpoint_id: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated delivery records for the authenticated user."""
    items, page_meta = await list_user_deliveries(
        db,
        user_id=current_user["_id"],
        pagination=pagination,
        status_filter=status_filter,
        endpoint_id=endpoint_id,
        event_type=event_type,
    )
    return success_response(
        data=[item.model_dump() for item in items],
        pagination=page_meta,
    )


@router.get(
    "/{delivery_id}",
    status_code=status.HTTP_200_OK,
    summary="Get delivery details and attempt history",
)
async def get_delivery_route(
    delivery_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a single delivery record along with its recorded attempt history."""
    detail = await get_user_delivery_detail(
        db,
        delivery_id=delivery_id,
        user_id=current_user["_id"],
    )
    return success_response(data=detail.model_dump())


@router.post(
    "/{delivery_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Manually retry a failed or DLQ delivery",
)
async def retry_delivery_route(
    delivery_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Queue a manual retry for a failed or dead-letter delivery."""
    retry_data = await manual_retry_delivery(
        db,
        delivery_id=delivery_id,
        user_id=current_user["_id"],
        settings=settings,
    )
    return success_response(
        message="Manual retry queued",
        data=retry_data.model_dump(),
    )
