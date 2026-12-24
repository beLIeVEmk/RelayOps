"""Top-level API router aggregating versioned route modules."""

from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    auth,
    deliveries,
    endpoints,
    events,
    health,
    incidents,
    settings,
)
from app.core.constants import API_V1_PREFIX

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(health.router, prefix=API_V1_PREFIX)
api_router.include_router(auth.router, prefix=API_V1_PREFIX)
api_router.include_router(endpoints.router, prefix=API_V1_PREFIX)
api_router.include_router(events.router, prefix=API_V1_PREFIX)
api_router.include_router(deliveries.router, prefix=API_V1_PREFIX)
api_router.include_router(incidents.router, prefix=API_V1_PREFIX)
api_router.include_router(settings.router, prefix=API_V1_PREFIX)
api_router.include_router(analytics.router, prefix=API_V1_PREFIX)
