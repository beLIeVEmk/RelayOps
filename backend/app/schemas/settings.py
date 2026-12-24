"""Pydantic schemas for notification preference settings APIs."""

from pydantic import BaseModel


class NotificationSettingsData(BaseModel):
    """Notification settings returned by GET /api/v1/settings/notifications."""

    email: str
    failure_alerts: bool
    dlq_alerts: bool
    recovery_alerts: bool


class UpdateNotificationSettingsRequest(BaseModel):
    """Payload for PATCH /api/v1/settings/notifications."""

    failure_alerts: bool | None = None
    dlq_alerts: bool | None = None
    recovery_alerts: bool | None = None


class NotificationPreferencesData(BaseModel):
    """Updated preferences returned by PATCH /api/v1/settings/notifications."""

    failure_alerts: bool
    dlq_alerts: bool
    recovery_alerts: bool
