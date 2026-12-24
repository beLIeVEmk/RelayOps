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

# Event & delivery statuses
EVENT_STATUS_ACCEPTED = "accepted"

DELIVERY_STATUS_QUEUED = "queued"
DELIVERY_STATUS_PROCESSING = "processing"
DELIVERY_STATUS_RETRY_SCHEDULED = "retry_scheduled"
DELIVERY_STATUS_SUCCESS = "success"
DELIVERY_STATUS_DEAD = "dead"

ATTEMPT_STATUS_SUCCESS = "success"
ATTEMPT_STATUS_FAILED = "failed"

# Incident statuses
INCIDENT_STATUS_OPEN = "open"
INCIDENT_STATUS_RESOLVED = "resolved"

# Notification types & statuses
NOTIFICATION_TYPE_FAILURE = "failure_alert"
NOTIFICATION_TYPE_DLQ = "dlq_alert"
NOTIFICATION_TYPE_RECOVERY = "recovery_alert"

NOTIFICATION_STATUS_PENDING = "pending"
NOTIFICATION_STATUS_SENT = "sent"
NOTIFICATION_STATUS_FAILED = "failed"

DEFAULT_TEST_EVENT_TYPE = "relayops.test"

# Pagination defaults
DEFAULT_PAGE = 1
DEFAULT_LIMIT = 20
MAX_LIMIT = 100
