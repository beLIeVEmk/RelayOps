"""Application-wide constants and collection names."""

API_V1_PREFIX = "/api/v1"

# MongoDB collection names
COLLECTION_USERS = "users"
COLLECTION_ENDPOINTS = "endpoints"
COLLECTION_EVENTS = "events"
COLLECTION_DELIVERIES = "deliveries"
COLLECTION_DELIVERY_ATTEMPTS = "delivery_attempts"
COLLECTION_INCIDENTS = "incidents"
COLLECTION_NOTIFICATION_LOGS = "notification_logs"

# Default notification preferences for new users
DEFAULT_NOTIFICATION_PREFERENCES = {
    "failure_alerts": True,
    "dlq_alerts": True,
    "recovery_alerts": True,
}

# Endpoint health statuses
ENDPOINT_HEALTH_HEALTHY = "healthy"
ENDPOINT_HEALTH_DEGRADED = "degraded"
ENDPOINT_HEALTH_UNHEALTHY = "unhealthy"

# Signing secret prefix
SIGNING_SECRET_PREFIX = "whsec_"

# Pagination defaults
DEFAULT_PAGE = 1
DEFAULT_LIMIT = 20
MAX_LIMIT = 100
