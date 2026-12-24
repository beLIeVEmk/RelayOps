"""Notification settings API routes."""

from typing import Any

from fastapi import APIRouter, Depends, status
from pymongo.asynchronous.database import AsyncDatabase

from app.database import get_db
from app.dependencies import get_current_user
from app.schemas.settings import UpdateNotificationSettingsRequest
from app.services.email_service import (
    get_user_notification_settings,
    update_user_notification_settings,
)
from app.utils.response import success_response

router = APIRouter(prefix="/settings", tags=["Settings"])


@router.get(
    "/notifications",
    status_code=status.HTTP_200_OK,
    summary="Get email notification settings",
)
async def get_notification_settings_route(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the authenticated user's email notification preferences."""
    data = get_user_notification_settings(current_user)
    return success_response(data=data.model_dump())


@router.patch(
    "/notifications",
    status_code=status.HTTP_200_OK,
    summary="Update email notification settings",
)
async def update_notification_settings_route(
    payload: UpdateNotificationSettingsRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Partially update the authenticated user's email notification preferences."""
    updated = await update_user_notification_settings(
        db, user_id=current_user["_id"], payload=payload
    )
    return success_response(
        message="Notification preferences updated",
        data=updated.model_dump(),
    )
