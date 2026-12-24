"""Incident management API routes."""

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pymongo.asynchronous.database import AsyncDatabase

from app.database import get_db
from app.dependencies import get_current_user
from app.services.incident_service import (
    get_user_incident_detail,
    list_user_incidents,
    resolve_user_incident,
)
from app.utils.pagination import PaginationParams
from app.utils.response import success_response

router = APIRouter(prefix="/incidents", tags=["Incidents"])


@router.get("", status_code=status.HTTP_200_OK, summary="List endpoint incidents")
async def list_incidents_route(
    pagination: PaginationParams = Depends(),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated incidents belonging to the authenticated user."""
    items, page_meta = await list_user_incidents(
        db,
        user_id=current_user["_id"],
        pagination=pagination,
        status_filter=status_filter,
    )
    return success_response(
        data=[item.model_dump() for item in items],
        pagination=page_meta,
    )


@router.get(
    "/{incident_id}",
    status_code=status.HTTP_200_OK,
    summary="Get incident details",
)
async def get_incident_route(
    incident_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Fetch a single incident owned by the authenticated user."""
    detail = await get_user_incident_detail(
        db, incident_id=incident_id, user_id=current_user["_id"]
    )
    return success_response(data=detail.model_dump())


@router.post(
    "/{incident_id}/resolve",
    status_code=status.HTTP_200_OK,
    summary="Manually resolve an incident",
)
async def resolve_incident_route(
    incident_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Manually mark an open incident as resolved."""
    resolved = await resolve_user_incident(
        db, incident_id=incident_id, user_id=current_user["_id"]
    )
    return success_response(
        message="Incident resolved successfully",
        data=resolved.model_dump(),
    )
