"""Webhook endpoint management API routes."""

from typing import Any

from fastapi import APIRouter, Body, Depends, status
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.schemas.endpoint import CreateEndpointRequest, UpdateEndpointRequest
from app.schemas.event import SendTestEventRequest
from app.services.endpoint_service import (
    deactivate_user_endpoint,
    get_user_endpoint,
    list_user_endpoints,
    register_endpoint,
    rotate_user_endpoint_secret,
    update_user_endpoint,
)
from app.services.event_service import send_test_event
from app.utils.pagination import PaginationParams
from app.utils.response import success_response

router = APIRouter(prefix="/endpoints", tags=["Endpoints"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Register a new webhook endpoint",
)
async def create_endpoint_route(
    payload: CreateEndpointRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Create a webhook endpoint and return its one-time signing secret."""
    endpoint_data = await register_endpoint(
        db,
        user_id=current_user["_id"],
        payload=payload,
        settings=settings,
    )
    return success_response(
        message="Endpoint registered successfully",
        data=endpoint_data.model_dump(),
    )


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List registered webhook endpoints",
)
async def list_endpoints_route(
    pagination: PaginationParams = Depends(),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated webhook endpoints owned by the authenticated user."""
    items, page_meta = await list_user_endpoints(
        db,
        user_id=current_user["_id"],
        pagination=pagination,
    )
    return success_response(
        data=[item.model_dump() for item in items],
        pagination=page_meta,
    )


@router.get(
    "/{endpoint_id}",
    status_code=status.HTTP_200_OK,
    summary="Get webhook endpoint details",
)
async def get_endpoint_route(
    endpoint_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Fetch a single endpoint owned by the authenticated user."""
    endpoint_data = await get_user_endpoint(
        db,
        endpoint_id=endpoint_id,
        user_id=current_user["_id"],
    )
    return success_response(data=endpoint_data.model_dump())


@router.patch(
    "/{endpoint_id}",
    status_code=status.HTTP_200_OK,
    summary="Update webhook endpoint configuration",
)
async def update_endpoint_route(
    endpoint_id: str,
    payload: UpdateEndpointRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Partially update an existing webhook endpoint."""
    updated = await update_user_endpoint(
        db,
        endpoint_id=endpoint_id,
        user_id=current_user["_id"],
        payload=payload,
        settings=settings,
    )
    return success_response(
        message="Endpoint updated successfully",
        data=updated.model_dump(),
    )


@router.delete(
    "/{endpoint_id}",
    status_code=status.HTTP_200_OK,
    summary="Deactivate a webhook endpoint",
)
async def delete_endpoint_route(
    endpoint_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Soft-delete (deactivate) a webhook endpoint without removing historical data."""
    await deactivate_user_endpoint(
        db,
        endpoint_id=endpoint_id,
        user_id=current_user["_id"],
    )
    return success_response(message="Endpoint deactivated successfully")


@router.post(
    "/{endpoint_id}/rotate-secret",
    status_code=status.HTTP_200_OK,
    summary="Rotate endpoint signing secret",
)
async def rotate_secret_route(
    endpoint_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Generate and persist a new encrypted signing secret, returning it once."""
    rotated = await rotate_user_endpoint_secret(
        db,
        endpoint_id=endpoint_id,
        user_id=current_user["_id"],
        settings=settings,
    )
    return success_response(
        message="Signing secret rotated successfully",
        data=rotated.model_dump(),
    )


@router.post(
    "/{endpoint_id}/test",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send a test event to an endpoint",
)
async def send_test_event_route(
    endpoint_id: str,
    payload: SendTestEventRequest | None = Body(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Queue a synthetic test event delivery for the specified endpoint."""
    request_payload = payload or SendTestEventRequest()
    result = await send_test_event(
        db,
        endpoint_id=endpoint_id,
        user_id=current_user["_id"],
        payload=request_payload,
        settings=settings,
    )
    return success_response(
        message="Test delivery queued",
        data=result.model_dump(),
    )
