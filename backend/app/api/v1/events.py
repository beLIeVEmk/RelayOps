"""Event ingestion and history API routes."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.schemas.event import PublishEventRequest
from app.services.event_service import (
    get_user_event_detail,
    list_user_events,
    publish_event,
)
from app.utils.pagination import PaginationParams
from app.utils.response import success_response

router = APIRouter(prefix="/events", tags=["Events"])


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Publish an event for asynchronous webhook delivery",
)
async def publish_event_route(
    payload: PublishEventRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Validate, deduplicate, persist, and route an incoming event."""
    event_data = await publish_event(
        db,
        user_id=current_user["_id"],
        payload=payload,
        idempotency_key=idempotency_key,
        settings=settings,
    )
    return success_response(
        message="Event accepted for processing",
        data=event_data.model_dump(),
    )


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List published events",
)
async def list_events_route(
    pagination: PaginationParams = Depends(),
    event_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    from_dt: datetime | None = Query(default=None, alias="from"),
    to_dt: datetime | None = Query(default=None, alias="to"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated events owned by the authenticated user."""
    items, page_meta = await list_user_events(
        db,
        user_id=current_user["_id"],
        pagination=pagination,
        event_type=event_type,
        status_filter=status_filter,
        from_dt=from_dt,
        to_dt=to_dt,
    )
    return success_response(
        data=[item.model_dump() for item in items],
        pagination=page_meta,
    )


@router.get(
    "/{event_id}",
    status_code=status.HTTP_200_OK,
    summary="Get event details and associated deliveries",
)
async def get_event_route(
    event_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a single event with original payload and delivery summaries."""
    detail = await get_user_event_detail(
        db,
        event_id=event_id,
        user_id=current_user["_id"],
    )
    return success_response(data=detail.model_dump())
