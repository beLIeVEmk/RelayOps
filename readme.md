# RelayOps — Reliable Webhook Delivery & Incident Management Platform

> A backend-heavy, production-style webhook delivery platform built using Python, FastAPI, MongoDB and Redis. It enables applications to publish events and reliably deliver them to registered HTTP endpoints with automatic retries, failure tracking, Dead Letter Queue (DLQ) management and email notifications.

- **Live Demo:** https://relayops-olive.vercel.app
- **API Docs (Swagger):** https://relayops-t68m.onrender.com/docs

---

# 1. Project Overview

## 1.1 What are we building?

RelayOps is a centralized webhook delivery platform.

It allows developers to register their application's HTTP endpoints and subscribe to particular event types.

Whenever an event occurs in their application, they send the event to RelayOps. RelayOps takes responsibility for delivering that event to all matching registered endpoints.

RelayOps handles:
- Event ingestion.
- Endpoint registration and management.
- Event-to-endpoint matching.
- Persistent event storage.
- Asynchronous HTTP delivery.
- Retry mechanisms with exponential backoff.
- Delivery attempt tracking.
- Dead Letter Queue (DLQ).
- Manual retry of failed events.
- Email notifications.
- Endpoint health monitoring.
- Delivery analytics.

## 1.2 Real-world example

Consider two applications:

**Service A — E-commerce application**
- Handles customer orders.
- Generates an `order.created` event whenever an order is placed.
- Publishes the event to RelayOps.

**Service B — Inventory application**
- Has registered its webhook URL with RelayOps.
- Subscribes to `order.created`.
- Wants to receive order information whenever an order is created.

The flow:

1. Service B registers its webhook URL with RelayOps.
2. Service A sends an event to RelayOps.
3. RelayOps identifies all active endpoints subscribed to that event type.
4. RelayOps creates delivery jobs.
5. Background workers pick up the jobs.
6. Workers send HTTP POST requests to the registered URLs.
7. Delivery results are persisted in MongoDB.
8. Failed requests are retried automatically.
9. Permanently failed deliveries are moved to the DLQ.
10. RelayOps sends email notifications to the endpoint owner.

**Important:** Service A does not directly call Service B. Service A publishes an event to RelayOps, and RelayOps manages the delivery to interested applications.

## 1.3 Project objectives

The project should demonstrate:

- REST API development using FastAPI.
- Asynchronous programming using Python.
- MongoDB data modeling and indexing.
- Redis-backed background job processing.
- Reliable event processing.
- Concurrency and failure handling.
- Retry mechanisms and exponential backoff.
- Idempotency and duplicate prevention.
- Authentication and authorization.
- Email integration.
- System monitoring and analytics.
- Clean modular backend architecture.

The frontend should remain minimal. Most engineering effort must go into the backend.

---

# 2. Technology Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Backend | Python 3.12+ | Application logic |
| API framework | FastAPI | REST APIs |
| Database | MongoDB | Persistent storage |
| ODM | PyMongo Async | MongoDB interaction |
| Background jobs | Celery | Job execution |
| Message broker | Redis | Job distribution |
| HTTP client | HTTPX | Outbound webhook requests |
| Authentication | JWT | User authentication |
| Password hashing | Argon2 | Secure password storage |
| Email | Resend or SMTP | Notification delivery |
| Frontend | React + TypeScript | Minimal dashboard |
| Styling | Tailwind CSS | UI styling |
| API documentation | Swagger / OpenAPI | API exploration |
| Containerization | Docker + Docker Compose | Local deployment |
| Testing | Pytest + HTTPX | Backend testing |

Use a modular monolith architecture. Do not split the application into multiple independent microservices.

The FastAPI application and Celery workers should run as separate processes but share the same codebase.

---

# 3. High-Level Architecture

```text
                    EXTERNAL APPLICATIONS
                              |
                              |
                       HTTP POST /events
                              |
                              v
                 +------------------------+
                 |      FASTAPI SERVER    |
                 |                        |
                 | Authentication         |
                 | Event Ingestion        |
                 | Endpoint Management    |
                 | Delivery Management    |
                 +------------------------+
                              |
                    1. Validate event
                    2. Find subscribers
                    3. Persist event
                    4. Create deliveries
                              |
                              v
                 +------------------------+
                 |        MONGODB         |
                 |                        |
                 | Users                  |
                 | Endpoints              |
                 | Events                 |
                 | Deliveries             |
                 | Incidents              |
                 | Notification Logs      |
                 +------------------------+
                              |
                              v
                 +------------------------+
                 |      REDIS BROKER      |
                 |                        |
                 | Pending background jobs|
                 +------------------------+
                              |
                              v
                 +------------------------+
                 |    CELERY WORKERS      |
                 |                        |
                 | Fetch delivery         |
                 | Send HTTP request      |
                 | Track response         |
                 | Schedule retries      |
                 | Update delivery status |
                 +------------------------+
                       |             |
                       |             |
                       v             v
                CUSTOMER URL     EMAIL SERVICE
                (HTTP POST)      (Resend/SMTP)
                       |
                       v
                DELIVERY RESPONSE
                       |
                       v
                    MONGODB

                 REACT DASHBOARD
                       |
                       v
                  FASTAPI SERVER
```

## 3.1 Important architectural principles

1. MongoDB is the source of truth. Redis is not the permanent storage for events or delivery history.
2. Event ingestion must persist events and delivery records before attempting to enqueue jobs.
3. API requests must not wait for webhook destinations to respond.
4. Webhook delivery must happen in background workers.
5. Every delivery attempt must be recorded.
6. A failed delivery must never silently disappear.
7. Workers must prevent multiple concurrent workers from processing the same delivery simultaneously.
8. The system must recover pending deliveries if publishing a background job to Redis fails.

### Reliability implementation

Use MongoDB delivery documents as the durable record of work.

After persisting a delivery with status `queued`, enqueue its Celery task.

If enqueueing fails, leave the MongoDB delivery record intact. A periodic dispatcher must scan for queued deliveries and enqueue them again.

Workers must atomically claim a delivery before processing it, using MongoDB `find_one_and_update`.

Use a processing lease so that deliveries stuck in `processing` after a worker crash can be recovered.

This prevents Redis from becoming a single point of data loss.

---

# 4. Complete Application Modules

The application must contain the following modules.

| Module | Responsibility |
|---|---|
| Authentication | Registration, login, JWT validation |
| User Management | User profile and account information |
| Endpoint Management | Register, update and manage webhook URLs |
| Event Ingestion | Receive and persist events |
| Event Routing | Match events with subscribed endpoints |
| Delivery Management | Create and manage delivery records |
| Background Processing | Asynchronous HTTP delivery |
| Retry Management | Exponential backoff and retry scheduling |
| DLQ Management | Handle permanently failed deliveries |
| Incident Management | Track endpoint failures and recovery |
| Email Notification | Send failure and recovery emails |
| Analytics | Calculate delivery statistics |
| Security | Authentication, authorization, signing and rate limiting |

---

# 5. API Design

All APIs must use the base URL:

```text
/api/v1
```

All APIs except registration and login require JWT authentication.

Use:

```http
Authorization: Bearer <access_token>
```

Use JSON for request and response bodies.

## 5.1 Authentication APIs

### API 1: Register User

`POST /api/v1/auth/register`

Creates a new RelayOps account.

Request:

```json
{
  "name": "Rahul",
  "email": "rahul@example.com",
  "password": "StrongPassword123"
}
```

Response — 201:

```json
{
  "success": true,
  "message": "Account created successfully",
  "data": {
    "user_id": "USER001",
    "name": "Rahul",
    "email": "rahul@example.com"
  }
}
```

Responsibilities:
- Validate input.
- Check whether the email already exists.
- Hash the password using Argon2.
- Save the user in MongoDB.
- Never return the password or password hash.

### API 2: Login

`POST /api/v1/auth/login`

Request:

```json
{
  "email": "rahul@example.com",
  "password": "StrongPassword123"
}
```

Response — 200:

```json
{
  "success": true,
  "message": "Login successful",
  "data": {
    "access_token": "<jwt-token>",
    "token_type": "bearer",
    "expires_in": 3600,
    "user": {
      "id": "USER001",
      "name": "Rahul",
      "email": "rahul@example.com"
    }
  }
}
```

Responsibilities:
- Verify credentials.
- Generate a signed JWT.
- Return the authenticated user's information.
- Use a configurable token expiration time.

### API 3: Get Current User

`GET /api/v1/auth/me`

Response — 200:

```json
{
  "success": true,
  "data": {
    "id": "USER001",
    "name": "Rahul",
    "email": "rahul@example.com",
    "created_at": "2026-12-03T10:00:00Z"
  }
}
```

Responsibilities:
- Extract and validate the JWT.
- Identify the current user.
- Return their profile.

---

## 5.2 Endpoint Management APIs

An endpoint represents the URL where a customer wants RelayOps to send webhook notifications.

A user can register multiple endpoints.

### API 4: Create Endpoint

`POST /api/v1/endpoints`

Request:

```json
{
  "name": "Inventory Service",
  "url": "https://inventory.example.com/webhooks/orders",
  "event_types": [
    "order.created",
    "order.cancelled"
  ]
}
```

Response — 201:

```json
{
  "success": true,
  "message": "Endpoint registered successfully",
  "data": {
    "endpoint_id": "END001",
    "name": "Inventory Service",
    "url": "https://inventory.example.com/webhooks/orders",
    "event_types": [
      "order.created",
      "order.cancelled"
    ],
    "active": true,
    "signing_secret": "<one-time-secret>",
    "created_at": "2026-12-03T10:00:00Z"
  }
}
```

Responsibilities:
- Validate the URL.
- Associate the endpoint with the authenticated user.
- Store its subscribed event types.
- Generate a cryptographically secure signing secret.
- Store the signing secret encrypted.
- Return the plaintext secret only during creation.
- Set the endpoint to active by default.

Important: The signing secret must not be returned by subsequent GET APIs.

Webhook destinations must be protected against SSRF (Server-Side Request Forgery). Reject localhost, private IP ranges, link-local addresses and cloud metadata addresses. Validate DNS resolution and the resolved IP at delivery time, disable redirects by default, and revalidate destinations to prevent DNS rebinding.

For local development, provide an explicit development-only configuration for local test endpoints. Never enable this bypass in production.

### API 5: List Endpoints

`GET /api/v1/endpoints`

Response — 200:

```json
{
  "success": true,
  "data": [
    {
      "endpoint_id": "END001",
      "name": "Inventory Service",
      "url": "https://inventory.example.com/webhooks/orders",
      "event_types": [
        "order.created",
        "order.cancelled"
      ],
      "active": true,
      "health_status": "healthy",
      "created_at": "2026-12-03T10:00:00Z"
    }
  ],
  "pagination": {
    "page": 1,
    "limit": 20,
    "total": 1
  }
}
```

Responsibilities:
- Fetch endpoints belonging to the authenticated user.
- Support pagination.
- Never expose signing secrets.
- Include basic health information.

### API 6: Get Endpoint Details

`GET /api/v1/endpoints/{endpoint_id}`

Response — 200:

```json
{
  "success": true,
  "data": {
    "endpoint_id": "END001",
    "name": "Inventory Service",
    "url": "https://inventory.example.com/webhooks/orders",
    "event_types": [
      "order.created",
      "order.cancelled"
    ],
    "active": true,
    "health_status": "healthy",
    "created_at": "2026-12-03T10:00:00Z"
  }
}
```

Responsibilities:
- Fetch endpoint information.
- Verify endpoint ownership.
- Return endpoint configuration without exposing secrets.

### API 7: Update Endpoint

`PATCH /api/v1/endpoints/{endpoint_id}`

Request:

```json
{
  "name": "Updated Inventory Service",
  "url": "https://inventory.example.com/api/webhooks",
  "event_types": [
    "order.created"
  ],
  "active": true
}
```

Response — 200:

```json
{
  "success": true,
  "message": "Endpoint updated successfully",
  "data": {
    "endpoint_id": "END001",
    "name": "Updated Inventory Service",
    "url": "https://inventory.example.com/api/webhooks",
    "event_types": [
      "order.created"
    ],
    "active": true
  }
}
```

Responsibilities:
- Allow partial updates.
- Verify ownership.
- Validate URLs and event types.
- Do not modify historical delivery records.

### API 8: Delete Endpoint

`DELETE /api/v1/endpoints/{endpoint_id}`

Response — 200:

```json
{
  "success": true,
  "message": "Endpoint deactivated successfully"
}
```

Responsibilities:
- Soft-delete or deactivate the endpoint.
- Do not physically delete historical events and deliveries.
- Prevent new events from being routed to it.
- Existing delivery records must retain their history.

### API 9: Rotate Signing Secret

`POST /api/v1/endpoints/{endpoint_id}/rotate-secret`

Response — 200:

```json
{
  "success": true,
  "message": "Signing secret rotated successfully",
  "data": {
    "endpoint_id": "END001",
    "signing_secret": "<new-one-time-secret>"
  }
}
```

Responsibilities:
- Generate a new secret.
- Encrypt and persist it.
- Return it only once.
- Ensure future delivery signatures use the new secret.
- Keep a safe transition policy for already queued deliveries.

### API 10: Send Test Event

`POST /api/v1/endpoints/{endpoint_id}/test`

Request:

```json
{
  "event_type": "relayops.test",
  "payload": {
    "message": "Testing webhook integration"
  }
}
```

Response — 202:

```json
{
  "success": true,
  "message": "Test delivery queued",
  "data": {
    "event_id": "EVTTEST001",
    "delivery_id": "DELTEST001",
    "status": "queued"
  }
}
```

Responsibilities:
- Generate a test event.
- Queue a delivery to the selected endpoint.
- Use the normal delivery pipeline.
- Mark the event as a test event.
- Keep test events distinguishable in analytics.

---

## 5.3 Event Ingestion APIs

This is the central part of RelayOps.

External applications call these APIs to publish events.

### API 11: Publish Event

`POST /api/v1/events`

Request headers:

```http
Authorization: Bearer <access_token>
Content-Type: application/json
Idempotency-Key: order-ORD101-created
```

Request:

```json
{
  "event_type": "order.created",
  "payload": {
    "order_id": "ORD101",
    "customer": "John",
    "amount": 2500,
    "currency": "INR"
  },
  "metadata": {
    "source": "order-service",
    "environment": "production"
  }
}
```

Response — 202:

```json
{
  "success": true,
  "message": "Event accepted for processing",
  "data": {
    "event_id": "EVT001",
    "event_type": "order.created",
    "status": "accepted",
    "matched_endpoints": 2,
    "created_at": "2026-12-03T10:00:00Z"
  }
}
```

Responsibilities:

1. Authenticate the publishing user.
2. Validate the event payload.
3. Check the idempotency key.
4. Find all active endpoints owned by the user that subscribe to this event type.
5. Persist the event in MongoDB.
6. Create one delivery document for each matching endpoint.
7. Publish delivery jobs to Redis through Celery.
8. Return immediately without waiting for destination HTTP requests.

Important:

- Use a unique compound index on `user_id + idempotency_key`.
- If the same idempotency key is submitted again with the same request, return the existing event.
- If the same key is reused with a different payload, return HTTP 409.
- If there are no matching endpoints, persist the event and return `matched_endpoints: 0`.
- Event acceptance does not mean webhook delivery succeeded.

The event and delivery records must be persisted before jobs are enqueued. Use a periodic dispatcher to recover queued jobs if enqueueing fails.

### API 12: List Events

`GET /api/v1/events`

Supported query parameters:

```text
?page=1
&limit=20
&event_type=order.created
&status=accepted
&from=2026-12-01T00:00:00Z
&to=2026-12-03T23:59:59Z
```

Response — 200:

```json
{
  "success": true,
  "data": [
    {
      "event_id": "EVT001",
      "event_type": "order.created",
      "status": "accepted",
      "matched_endpoints": 2,
      "created_at": "2026-12-03T10:00:00Z"
    }
  ],
  "pagination": {
    "page": 1,
    "limit": 20,
    "total": 1
  }
}
```

Responsibilities:
- Fetch events belonging to the authenticated user.
- Filter by event type and date.
- Support pagination.
- Avoid returning unnecessarily large payloads in list responses.

### API 13: Get Event Details

`GET /api/v1/events/{event_id}`

Response — 200:

```json
{
  "success": true,
  "data": {
    "event_id": "EVT001",
    "event_type": "order.created",
    "payload": {
      "order_id": "ORD101",
      "customer": "John",
      "amount": 2500,
      "currency": "INR"
    },
    "matched_endpoints": 2,
    "created_at": "2026-12-03T10:00:00Z",
    "deliveries": [
      {
        "delivery_id": "DEL001",
        "endpoint_id": "END001",
        "status": "success"
      },
      {
        "delivery_id": "DEL002",
        "endpoint_id": "END002",
        "status": "retry_scheduled"
      }
    ]
  }
}
```

Responsibilities:
- Fetch event details.
- Verify ownership.
- Include associated delivery summaries.
- Return the original event payload.

---

## 5.4 Delivery Management APIs

A delivery represents one attempt sequence to send an event to one registered endpoint.

One event can create multiple deliveries.

For example:

```text
Event: order.created

Endpoint 1: Inventory Service
    Delivery: DEL001

Endpoint 2: Email Service
    Delivery: DEL002

Endpoint 3: Analytics Service
    Delivery: DEL003
```

### API 14: List Deliveries

`GET /api/v1/deliveries`

Query parameters:

```text
?page=1
&limit=20
&status=failed
&endpoint_id=END001
&event_type=order.created
```

Response — 200:

```json
{
  "success": true,
  "data": [
    {
      "delivery_id": "DEL001",
      "event_id": "EVT001",
      "endpoint_id": "END001",
      "event_type": "order.created",
      "status": "retry_scheduled",
      "attempt_count": 2,
      "next_retry_at": "2026-12-03T10:05:00Z",
      "created_at": "2026-12-03T10:00:00Z"
    }
  ],
  "pagination": {
    "page": 1,
    "limit": 20,
    "total": 1
  }
}
```

Responsibilities:
- List delivery records for the authenticated user.
- Support filtering and pagination.
- Display the current delivery state.

### API 15: Get Delivery Details

`GET /api/v1/deliveries/{delivery_id}`

Response — 200:

```json
{
  "success": true,
  "data": {
    "delivery_id": "DEL001",
    "event_id": "EVT001",
    "endpoint_id": "END001",
    "status": "retry_scheduled",
    "attempt_count": 2,
    "attempts": [
      {
        "attempt_number": 1,
        "status": "failed",
        "http_status": 503,
        "error": "Service Unavailable",
        "duration_ms": 120,
        "created_at": "2026-12-03T10:00:00Z"
      },
      {
        "attempt_number": 2,
        "status": "failed",
        "http_status": 503,
        "error": "Service Unavailable",
        "duration_ms": 95,
        "created_at": "2026-12-03T10:00:05Z"
      }
    ],
    "next_retry_at": "2026-12-03T10:00:15Z"
  }
}
```

Responsibilities:
- Return delivery information.
- Include individual attempt history.
- Include the latest response status.
- Verify ownership.

Do not expose sensitive destination credentials or signing secrets.

### API 16: Manually Retry Delivery

`POST /api/v1/deliveries/{delivery_id}/retry`

Response — 202:

```json
{
  "success": true,
  "message": "Manual retry queued",
  "data": {
    "delivery_id": "DEL001",
    "status": "queued"
  }
}
```

Responsibilities:
- Allow manual retries for failed or DLQ deliveries.
- Verify ownership.
- Prevent simultaneous manual retries.
- Reset the retry schedule.
- Preserve previous attempt history.
- Create a new attempt when the worker executes the job.

Manual retry must not be allowed for a delivery already being processed.

---

## 5.5 Incident Management APIs

An incident represents an endpoint-level failure condition.

For example, if an endpoint repeatedly returns HTTP 503, RelayOps should create an incident.

An incident should not be created for every failed HTTP attempt. Multiple failures can belong to one incident.

### API 17: List Incidents

`GET /api/v1/incidents`

Query parameters:

```text
?status=open
&page=1
&limit=20
```

Response — 200:

```json
{
  "success": true,
  "data": [
    {
      "incident_id": "INC001",
      "endpoint_id": "END001",
      "endpoint_name": "Inventory Service",
      "title": "Repeated webhook delivery failures",
      "status": "open",
      "failure_count": 5,
      "created_at": "2026-12-03T10:00:00Z"
    }
  ],
  "pagination": {
    "page": 1,
    "limit": 20,
    "total": 1
  }
}
```

### API 18: Get Incident Details

`GET /api/v1/incidents/{incident_id}`

Response — 200:

```json
{
  "success": true,
  "data": {
    "incident_id": "INC001",
    "endpoint_id": "END001",
    "title": "Repeated webhook delivery failures",
    "status": "open",
    "failure_count": 5,
    "last_error": "HTTP 503 Service Unavailable",
    "created_at": "2026-12-03T10:00:00Z"
  }
}
```

### API 19: Resolve Incident

`POST /api/v1/incidents/{incident_id}/resolve`

Response — 200:

```json
{
  "success": true,
  "message": "Incident resolved successfully",
  "data": {
    "incident_id": "INC001",
    "status": "resolved",
    "resolved_at": "2026-12-03T11:00:00Z"
  }
}
```

Responsibilities:
- Verify ownership.
- Mark an incident resolved.
- Record the resolution timestamp.
- Preserve incident history.

An incident may also be automatically resolved when the endpoint successfully recovers. Automatic recovery must be implemented separately from manual resolution.

---

## 5.6 Analytics APIs

### API 20: Get Dashboard Analytics

`GET /api/v1/analytics/overview`

Query parameters:

```text
?period=24h
```

Supported periods:
- `24h`
- `7d`
- `30d`

Response — 200:

```json
{
  "success": true,
  "data": {
    "total_events": 1200,
    "total_deliveries": 2400,
    "successful_deliveries": 2200,
    "failed_deliveries": 100,
    "pending_deliveries": 100,
    "success_rate": 91.67,
    "average_latency_ms": 245,
    "open_incidents": 3,
    "active_endpoints": 8
  }
}
```

Responsibilities:
- Aggregate event and delivery information.
- Calculate success and failure rates.
- Calculate average delivery latency.
- Return endpoint and incident counts.
- Support date-based analytics.

Define the metrics carefully. For example, success rate should use terminal deliveries only, excluding queued and retry-scheduled deliveries.

### API 21: Get Delivery Time Series

`GET /api/v1/analytics/delivery-trends`

Query parameters:

```text
?period=7d
&interval=1d
```

Response — 200:

```json
{
  "success": true,
  "data": [
    {
      "date": "2026-12-01",
      "successful": 320,
      "failed": 12
    },
    {
      "date": "2026-12-02",
      "successful": 410,
      "failed": 18
    }
  ]
}
```

Responsibilities:
- Return time-bucketed delivery statistics.
- Support frontend charts.

---

## 5.7 Notification Settings APIs

### API 22: Get Notification Settings

`GET /api/v1/settings/notifications`

Response — 200:

```json
{
  "success": true,
  "data": {
    "email": "rahul@example.com",
    "failure_alerts": true,
    "dlq_alerts": true,
    "recovery_alerts": true
  }
}
```

### API 23: Update Notification Settings

`PATCH /api/v1/settings/notifications`

Request:

```json
{
  "failure_alerts": true,
  "dlq_alerts": true,
  "recovery_alerts": false
}
```

Response — 200:

```json
{
  "success": true,
  "message": "Notification preferences updated",
  "data": {
    "failure_alerts": true,
    "dlq_alerts": true,
    "recovery_alerts": false
  }
}
```

Responsibilities:
- Allow users to control their email notifications.
- Respect these preferences when generating notifications.
- Never send duplicate alerts for the same incident transition.

---

# 6. MongoDB Database Design

Use the following collections.

```text
relayops
    |
    |-- users
    |-- endpoints
    |-- events
    |-- deliveries
    |-- incidents
    |-- notification_logs
```

All timestamps must be stored in UTC.

Use MongoDB ObjectIds internally. Return stable string IDs in API responses.

## 6.1 Users Collection

Collection: `users`

```json
{
  "_id": "ObjectId",
  "name": "Rahul",
  "email": "rahul@example.com",
  "password_hash": "<argon2-hash>",
  "notification_preferences": {
    "failure_alerts": true,
    "dlq_alerts": true,
    "recovery_alerts": true
  },
  "created_at": "ISODate",
  "updated_at": "ISODate"
}
```

Indexes:
- Unique index on `email`.
- Index on `created_at`.

## 6.2 Endpoints Collection

Collection: `endpoints`

```json
{
  "_id": "ObjectId",
  "user_id": "ObjectId",
  "name": "Inventory Service",
  "url": "https://inventory.example.com/webhooks",
  "event_types": [
    "order.created",
    "order.cancelled"
  ],
  "signing_secret_encrypted": "<encrypted-secret>",
  "active": true,
  "health_status": "healthy",
  "consecutive_failures": 0,
  "created_at": "ISODate",
  "updated_at": "ISODate"
}
```

Indexes:
- Compound index on `user_id + active`.
- Index on `event_types + active`.
- Index on `created_at`.

## 6.3 Events Collection

Collection: `events`

```json
{
  "_id": "ObjectId",
  "user_id": "ObjectId",
  "event_type": "order.created",
  "payload": {
    "order_id": "ORD101",
    "amount": 2500
  },
  "metadata": {
    "source": "order-service",
    "environment": "production"
  },
  "idempotency_key": "order-ORD101-created",
  "request_hash": "<sha256-request-hash>",
  "is_test": false,
  "matched_endpoints": 2,
  "created_at": "ISODate"
}
```

Indexes:
- Unique compound index on `user_id + idempotency_key`.
- Compound index on `user_id + created_at`.
- Compound index on `user_id + event_type + created_at`.

The idempotency key must be unique per user.

## 6.4 Deliveries Collection

Collection: `deliveries`

This is the most important collection in the project.

```json
{
  "_id": "ObjectId",
  "user_id": "ObjectId",
  "event_id": "ObjectId",
  "endpoint_id": "ObjectId",
  "target_url_snapshot": "https://inventory.example.com/webhooks",
  "event_type": "order.created",
  "status": "queued",
  "attempt_count": 0,
  "max_attempts": 5,
  "next_retry_at": null,
  "lease_expires_at": null,
  "last_http_status": null,
  "last_error": null,
  "last_latency_ms": null,
  "created_at": "ISODate",
  "updated_at": "ISODate",
  "completed_at": null
}
```

Allowed statuses:

```text
queued
processing
retry_scheduled
success
dead
```

Meaning:

- `queued`: Waiting to be processed.
- `processing`: A worker has claimed the delivery.
- `retry_scheduled`: A failed attempt will be retried.
- `success`: Delivery succeeded.
- `dead`: All automatic attempts exhausted.

Indexes:
- Compound index on `user_id + created_at`.
- Compound index on `user_id + status + created_at`.
- Compound index on `endpoint_id + created_at`.
- Index on `next_retry_at`.
- Index on `lease_expires_at`.

## 6.5 Delivery Attempts Collection

Collection: `delivery_attempts`

Store every individual HTTP attempt separately instead of continuously expanding a delivery document.

```json
{
  "_id": "ObjectId",
  "delivery_id": "ObjectId",
  "attempt_number": 1,
  "status": "failed",
  "http_status": 503,
  "response_body_excerpt": "Service Unavailable",
  "error": "HTTP 503",
  "duration_ms": 120,
  "created_at": "ISODate"
}
```

Indexes:
- Compound index on `delivery_id + attempt_number`.
- Index on `created_at`.

Each delivery must have a complete attempt history.

## 6.6 Incidents Collection

Collection: `incidents`

```json
{
  "_id": "ObjectId",
  "user_id": "ObjectId",
  "endpoint_id": "ObjectId",
  "title": "Repeated webhook delivery failures",
  "status": "open",
  "failure_count": 5,
  "last_error": "HTTP 503",
  "created_at": "ISODate",
  "resolved_at": null
}
```

Indexes:
- Compound index on `user_id + status + created_at`.
- Index on `endpoint_id + status`.

There should normally be only one open incident per endpoint. Enforce this using an appropriate partial unique index.

## 6.7 Notification Logs Collection

Collection: `notification_logs`

```json
{
  "_id": "ObjectId",
  "user_id": "ObjectId",
  "incident_id": "ObjectId",
  "type": "failure_alert",
  "recipient": "rahul@example.com",
  "subject": "Webhook delivery failure",
  "status": "sent",
  "provider_message_id": "EMAIL001",
  "error": null,
  "created_at": "ISODate"
}
```

Allowed statuses:

```text
pending
sent
failed
```

Indexes:
- Compound index on `user_id + created_at`.
- Index on `incident_id + type`.

Use a uniqueness or deduplication mechanism for notification transitions so repeated worker executions do not send duplicate alerts.

---

# 7. Core Backend Workflows

This section describes what each module actually does and how all modules connect.

## 7.1 Authentication Module

Responsibilities:
- User registration.
- Login.
- Password hashing.
- JWT creation and validation.
- Current-user identification.
- Route protection.

APIs:
- `POST /auth/register`
- `POST /auth/login`
- `GET /auth/me`

Collections:
- `users`

All other protected modules must use the authenticated user ID.

Never trust a `user_id` supplied by the frontend.

## 7.2 Endpoint Management Module

Responsibilities:
- Create endpoints.
- List endpoints.
- Update endpoint details.
- Deactivate endpoints.
- Generate signing secrets.
- Rotate signing secrets.
- Validate destination URLs.
- Maintain endpoint health.

APIs:
- `POST /endpoints`
- `GET /endpoints`
- `GET /endpoints/{id}`
- `PATCH /endpoints/{id}`
- `DELETE /endpoints/{id}`
- `POST /endpoints/{id}/rotate-secret`
- `POST /endpoints/{id}/test`

Collections:
- `endpoints`

Endpoint health:

```text
healthy
degraded
unhealthy
```

For the initial implementation:
- Healthy: No recent consecutive failures.
- Degraded: Several consecutive failures.
- Unhealthy: Endpoint has crossed a configured failure threshold.

Keep endpoint health separate from individual delivery status.

## 7.3 Event Ingestion Module

Responsibilities:
- Accept events from external applications.
- Validate the event type and payload.
- Validate idempotency keys.
- Find matching endpoints.
- Create event records.
- Create associated delivery records.
- Trigger background processing.

API:
- `POST /events`

Collections:
- `events`
- `endpoints`
- `deliveries`

Important implementation detail:

If an event matches three endpoints, create three separate delivery documents.

The event itself should only be stored once.

## 7.4 Event Routing Module

Responsibilities:
- Find endpoints belonging to the authenticated user.
- Match the event type against endpoint subscriptions.
- Ignore inactive endpoints.
- Create delivery jobs for matching endpoints.

Example:

```text
Incoming event:
    order.created

Registered endpoints:

Inventory Service:
    order.created
    order.cancelled

Email Service:
    user.registered

Analytics Service:
    order.created

Matched endpoints:
    Inventory Service
    Analytics Service
```

Only matching active endpoints receive the event.

## 7.5 Delivery Management Module

Responsibilities:
- Create delivery records.
- Track delivery status.
- Fetch delivery history.
- Retrieve attempt details.
- Support manual retries.

APIs:
- `GET /deliveries`
- `GET /deliveries/{id}`
- `POST /deliveries/{id}/retry`

Collections:
- `deliveries`
- `delivery_attempts`

The delivery record represents the overall delivery process to one endpoint. Each individual HTTP request is represented by a separate delivery attempt.

## 7.6 Background Processing Module

This is one of the most important modules.

Use Celery with Redis as the broker.

FastAPI should not directly execute outgoing webhook HTTP calls.

Instead:

1. FastAPI creates a delivery record in MongoDB.
2. FastAPI enqueues a Celery task containing the delivery ID.
3. Redis stores the background task.
4. Celery worker receives the task.
5. Worker atomically claims the delivery.
6. Worker fetches event and endpoint details from MongoDB.
7. Worker sends the HTTP POST request.
8. Worker records the response.
9. Worker updates delivery status.

Use HTTPX for outbound requests.

Suggested delivery request:

```http
POST https://inventory.example.com/webhooks
Content-Type: application/json
X-RelayOps-Event: order.created
X-RelayOps-Delivery: DEL001
X-RelayOps-Signature: sha256=<signature>
```

Payload:

```json
{
  "event_id": "EVT001",
  "event_type": "order.created",
  "created_at": "2026-12-03T10:00:00Z",
  "data": {
    "order_id": "ORD101",
    "amount": 2500
  }
}
```

Generate the signature using HMAC-SHA256 over the exact serialized request body and the endpoint's signing secret.

The receiving application should be able to independently verify the signature.

Delivery success:
- HTTP 2xx responses count as successful.
- HTTP 4xx and 5xx responses count as failed.
- Connection errors and timeouts count as failed.
- Disable automatic redirects by default.

Use a configurable request timeout, initially 10 seconds.

## 7.7 Retry Management Module

Use exponential backoff.

Initial configuration:

```text
Maximum attempts: 5

Attempt 1:
    Immediate

Attempt 2:
    Wait 5 seconds

Attempt 3:
    Wait 10 seconds

Attempt 4:
    Wait 20 seconds

Attempt 5:
    Wait 40 seconds
```

Suggested formula:

```python
delay = base_delay * (2 ** (attempt_number - 1))
```

Add small random jitter to avoid many deliveries retrying simultaneously.

Responsibilities:
- Identify failed delivery attempts.
- Schedule retries.
- Update `next_retry_at`.
- Track attempt count.
- Mark permanently failed deliveries as dead.
- Trigger incident creation and notifications.

For the MVP, use Celery retry scheduling and persist every retry state in MongoDB.

Do not rely solely on Celery's internal retry count.

## 7.8 Dead Letter Queue Module

A delivery enters the DLQ when it exhausts all automatic retry attempts.

In this project, DLQ is represented by deliveries with status `dead`.

Responsibilities:
- Identify permanently failed deliveries.
- Expose failed deliveries through the dashboard.
- Allow manual retries.
- Preserve all previous attempts.
- Notify endpoint owners.

There is no need to build a separate external message broker just for the DLQ in the first version.

APIs:
- `GET /deliveries?status=dead`
- `POST /deliveries/{id}/retry`

## 7.9 Incident Management Module

Responsibilities:
- Detect repeated endpoint failures.
- Create incidents.
- Associate incidents with endpoints.
- Track failure counts.
- Track recovery.
- Resolve incidents.
- Trigger email notifications.

Suggested logic:

```text
Endpoint receives repeated failures.

If consecutive_failures >= 5:
    Create an incident if one is not already open.
    Mark endpoint unhealthy.
    Trigger failure notification.

If a subsequent delivery succeeds:
    Reset consecutive_failures.
    Mark endpoint healthy.
    Resolve the open incident automatically.
    Trigger recovery notification.
```

Manual incident resolution must not automatically cancel queued delivery jobs.

APIs:
- `GET /incidents`
- `GET /incidents/{id}`
- `POST /incidents/{id}/resolve`

## 7.10 Email Notification Module

Use Resend or SMTP.

Send emails for:

1. Repeated endpoint failures.
2. Delivery moved to DLQ.
3. Endpoint recovery.

Example:

```text
Subject: RelayOps - Webhook Failure Alert

Hello Rahul,

Your webhook endpoint has encountered repeated failures.

Endpoint:
https://inventory.example.com/webhooks

Event:
order.created

Failure count:
5

Latest response:
HTTP 503 Service Unavailable

The delivery has been moved to the Dead Letter Queue.

Please check your endpoint and retry the delivery
from your RelayOps dashboard.

Regards,
RelayOps
```

Responsibilities:
- Send email asynchronously.
- Respect user notification preferences.
- Record every notification in MongoDB.
- Track email delivery errors.
- Prevent duplicate incident notifications.

Email failures must not block webhook delivery processing.

## 7.11 Analytics Module

Responsibilities:
- Calculate total events.
- Calculate successful deliveries.
- Calculate failed deliveries.
- Calculate pending deliveries.
- Calculate success rate.
- Calculate average response latency.
- Calculate active endpoints.
- Calculate open incidents.
- Return time-series statistics.

Use MongoDB aggregation pipelines.

Avoid loading all delivery documents into Python just to calculate statistics.

For larger datasets, use appropriate indexes and consider pre-aggregated statistics as a future enhancement.

---

# 8. Complete End-to-End Execution Flow

This is the most important workflow to implement and test.

Consider the following setup:

```text
User:
    Rahul

Endpoint 1:
    Inventory Service
    https://inventory.example.com/webhooks
    Subscribed to: order.created

Endpoint 2:
    Analytics Service
    https://analytics.example.com/webhooks
    Subscribed to: order.created

Endpoint 3:
    Email Service
    https://email.example.com/webhooks
    Subscribed to: user.registered
```

### Scenario: An order is created

**Step 1: Service A publishes an event.**

```http
POST /api/v1/events
```

```json
{
  "event_type": "order.created",
  "payload": {
    "order_id": "ORD101",
    "amount": 2500
  }
}
```

**Step 2: FastAPI receives the request.**

- Authenticates Rahul.
- Validates the request.
- Checks idempotency.
- Identifies matching endpoints.

**Step 3: Event Routing executes.**

Matching endpoints:

```text
Inventory Service
Analytics Service
```

Email Service is ignored because it does not subscribe to `order.created`.

**Step 4: MongoDB stores the event.**

```text
EVT001
```

Two delivery documents are created:

```text
DEL001 -> Inventory Service
DEL002 -> Analytics Service
```

**Step 5: Jobs are pushed to Redis.**

Celery tasks are created for both delivery IDs.

**Step 6: Background workers process jobs.**

```text
Worker 1 -> DEL001
Worker 2 -> DEL002
```

**Step 7: HTTP delivery occurs.**

Inventory Service responds:

```text
200 OK
```

Analytics Service responds:

```text
503 Service Unavailable
```

**Step 8: MongoDB is updated.**

```text
DEL001 -> success
DEL002 -> retry_scheduled
```

Both attempts are recorded.

**Step 9: Retry worker executes.**

After the configured delay, DEL002 is attempted again.

If it succeeds:

```text
DEL002 -> success
```

If all five attempts fail:

```text
DEL002 -> dead
```

**Step 10: Incident and email notifications.**

If the failure threshold is reached:
- Create an incident.
- Mark the endpoint unhealthy.
- Send an email to Rahul.
- Record the notification.

**Step 11: Rahul opens the dashboard.**

He can see:
- Original event.
- Both delivery records.
- Every delivery attempt.
- Failed endpoint.
- Incident details.
- Manual retry option.

This entire process should work without the frontend being open.

---

# 9. Frontend Design

The frontend should be deliberately minimal.

Use React + TypeScript + Tailwind CSS.

Do not spend excessive time on frontend styling or complex animations.

Build a clean, modern developer dashboard similar to a simplified Stripe developer dashboard.

## 9.1 Application Layout

A sidebar with the following navigation:

```text
RELAYOPS

Overview
Endpoints
Events
Deliveries
Incidents
Settings

----------------

Account
Logout
```

Use a clean light or dark theme with consistent spacing and simple status indicators.

## 9.2 Page 1: Login / Registration

Features:
- Email.
- Password.
- Name during registration.
- Login and registration forms.
- JWT-based authentication.
- Redirect to dashboard after login.

APIs:
- `POST /auth/register`
- `POST /auth/login`
- `GET /auth/me`

## 9.3 Page 2: Overview Dashboard

Display metric cards:

```text
+----------------+  +----------------+
| Total Events   |  | Success Rate   |
| 1,200          |  | 91.67%         |
+----------------+  +----------------+

+----------------+  +----------------+
| Failed         |  | Open Incidents |
| 100            |  | 3              |
+----------------+  +----------------+
```

Include:
- Delivery success/failure chart.
- Recent events.
- Recent failed deliveries.
- Active endpoint count.
- Open incidents.

APIs:
- `GET /analytics/overview`
- `GET /analytics/delivery-trends`
- `GET /events`
- `GET /incidents`

## 9.4 Page 3: Endpoints

Display a table:

| Endpoint Name | URL | Events | Health | Actions |
|---|---|---|---|---|
| Inventory | inventory... | 2 | Healthy | Edit |
| Analytics | analytics... | 1 | Unhealthy | Edit |

Features:
- Add endpoint.
- Edit endpoint.
- Deactivate endpoint.
- View subscriptions.
- Copy webhook URL.
- Copy signing secret immediately after creation.
- Rotate signing secret.
- Send test event.

APIs:
- `POST /endpoints`
- `GET /endpoints`
- `GET /endpoints/{id}`
- `PATCH /endpoints/{id}`
- `DELETE /endpoints/{id}`
- `POST /endpoints/{id}/rotate-secret`
- `POST /endpoints/{id}/test`

## 9.5 Page 4: Events

Display a table:

| Event ID | Event Type | Endpoints | Created At |
|---|---|---|---|
| EVT001 | order.created | 2 | Dec 03 |
| EVT002 | user.registered | 1 | Dec 03 |

Features:
- View event details.
- View original payload.
- View associated deliveries.
- Filter by event type.
- Filter by date.
- Pagination.

APIs:
- `GET /events`
- `GET /events/{id}`

## 9.6 Page 5: Deliveries

Display:

| Delivery ID | Endpoint | Attempts | Status |
|---|---|---|---|
| DEL001 | Inventory | 1 | Success |
| DEL002 | Analytics | 3 | Retry Scheduled |
| DEL003 | Email | 5 | Dead |

Features:
- Filter by status.
- View delivery details.
- View HTTP response codes.
- View attempt history.
- View latency.
- Manually retry failed deliveries.

APIs:
- `GET /deliveries`
- `GET /deliveries/{id}`
- `POST /deliveries/{id}/retry`

## 9.7 Page 6: Incidents

Display:

| Incident | Endpoint | Failures | Status |
|---|---|---:|---|
| INC001 | Analytics | 5 | Open |
| INC002 | Inventory | 8 | Resolved |

Features:
- View incident details.
- View latest error.
- View related deliveries.
- Manually resolve an incident.

APIs:
- `GET /incidents`
- `GET /incidents/{id}`
- `POST /incidents/{id}/resolve`

## 9.8 Page 7: Settings

Features:
- View account information.
- Configure failure email alerts.
- Configure DLQ email alerts.
- Configure recovery email alerts.
- Logout.

APIs:
- `GET /auth/me`
- `GET /settings/notifications`
- `PATCH /settings/notifications`

---

# 10. Backend Project Structure

Use the following structure.

```text
relayops/
│
├── backend/
│   │
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── dependencies.py
│   │   │
│   │   ├── api/
│   │   │   ├── router.py
│   │   │   └── v1/
│   │   │       ├── auth.py
│   │   │       ├── endpoints.py
│   │   │       ├── events.py
│   │   │       ├── deliveries.py
│   │   │       ├── incidents.py
│   │   │       ├── analytics.py
│   │   │       └── settings.py
│   │   │
│   │   ├── models/
│   │   │   ├── user.py
│   │   │   ├── endpoint.py
│   │   │   ├── event.py
│   │   │   ├── delivery.py
│   │   │   ├── delivery_attempt.py
│   │   │   ├── incident.py
│   │   │   └── notification.py
│   │   │
│   │   ├── schemas/
│   │   │   ├── auth.py
│   │   │   ├── endpoint.py
│   │   │   ├── event.py
│   │   │   ├── delivery.py
│   │   │   ├── incident.py
│   │   │   ├── analytics.py
│   │   │   └── settings.py
│   │   │
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   ├── endpoint_service.py
│   │   │   ├── event_service.py
│   │   │   ├── routing_service.py
│   │   │   ├── delivery_service.py
│   │   │   ├── retry_service.py
│   │   │   ├── incident_service.py
│   │   │   ├── email_service.py
│   │   │   └── analytics_service.py
│   │   │
│   │   ├── workers/
│   │   │   ├── celery_app.py
│   │   │   ├── delivery_worker.py
│   │   │   ├── notification_worker.py
│   │   │   └── dispatcher.py
│   │   │
│   │   ├── core/
│   │   │   ├── security.py
│   │   │   ├── exceptions.py
│   │   │   ├── middleware.py
│   │   │   ├── constants.py
│   │   │   ├── signing.py
│   │   │   └── url_security.py
│   │   │
│   │   └── utils/
│   │       ├── pagination.py
│   │       ├── response.py
│   │       └── datetime.py
│   │
│   ├── tests/
│   │   ├── test_auth.py
│   │   ├── test_endpoints.py
│   │   ├── test_events.py
│   │   ├── test_deliveries.py
│   │   ├── test_retries.py
│   │   ├── test_incidents.py
│   │   └── test_idempotency.py
│   │
│   ├── requirements.txt
│   └── Dockerfile
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── hooks/
│   │   ├── context/
│   │   ├── types/
│   │   └── App.tsx
│   ├── package.json
│   └── Dockerfile
│
├── examples/
│   └── receiver/
│       ├── main.py
│       └── README.md
│
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

Keep business logic out of API route files. Routes should validate requests, call services and return responses.

---

# 11. API-to-Module Mapping

This table is the implementation reference for the coding agent.

| API Group | API | Module | Collections |
|---|---|---|---|
| Auth | Register | Authentication | users |
| Auth | Login | Authentication | users |
| Auth | Current user | Authentication | users |
| Endpoints | Create | Endpoint Management | endpoints |
| Endpoints | List | Endpoint Management | endpoints |
| Endpoints | Details | Endpoint Management | endpoints |
| Endpoints | Update | Endpoint Management | endpoints |
| Endpoints | Delete | Endpoint Management | endpoints |
| Endpoints | Rotate secret | Endpoint Management | endpoints |
| Endpoints | Test event | Event + Delivery | events, deliveries |
| Events | Publish | Event Ingestion + Routing | events, endpoints, deliveries |
| Events | List | Event Management | events |
| Events | Details | Event Management | events, deliveries |
| Deliveries | List | Delivery Management | deliveries |
| Deliveries | Details | Delivery Management | deliveries, delivery_attempts |
| Deliveries | Manual retry | Retry Management | deliveries |
| Incidents | List | Incident Management | incidents |
| Incidents | Details | Incident Management | incidents |
| Incidents | Resolve | Incident Management | incidents |
| Analytics | Overview | Analytics | events, deliveries, incidents, endpoints |
| Analytics | Trends | Analytics | deliveries |
| Settings | Get notifications | Notification Settings | users |
| Settings | Update notifications | Notification Settings | users |

---

# 12. Error Handling Standards

Use consistent HTTP status codes.

| Status | Meaning |
|---|---|
| 200 | Successful request |
| 201 | Resource created |
| 202 | Request accepted for background processing |
| 204 | Successful request without response body |
| 400 | Invalid request |
| 401 | Missing or invalid authentication |
| 403 | Authenticated but not authorized |
| 404 | Resource not found |
| 409 | Duplicate or conflicting operation |
| 422 | Request validation failure |
| 429 | Rate limit exceeded |
| 500 | Internal server error |
| 503 | Temporarily unavailable |

Use a consistent error response:

```json
{
  "success": false,
  "error": {
    "code": "ENDPOINT_NOT_FOUND",
    "message": "The requested endpoint does not exist"
  }
}
```

Never expose stack traces, secrets, internal database errors or sensitive information in API responses.

Use structured application logs with request IDs, event IDs and delivery IDs.

---

# 13. Security Requirements

These requirements are part of the project, not optional polish.

1. Hash passwords using Argon2.
2. Use JWT authentication for protected APIs.
3. Ensure every database query is scoped to the authenticated user.
4. Never expose signing secrets through GET APIs.
5. Encrypt endpoint signing secrets at rest using an application encryption key.
6. Use HMAC-SHA256 for outgoing webhook signatures.
7. Verify all inbound API payloads using Pydantic schemas.
8. Implement rate limiting.
9. Protect outbound HTTP requests against SSRF.
10. Reject unsafe URL redirects.
11. Set HTTP request timeouts.
12. Avoid logging passwords, access tokens or signing secrets.
13. Configure CORS for the frontend origin.
14. Keep all credentials in environment variables.
15. Validate event payload size and endpoint subscription limits.

---

# 14. Docker and Local Development

The entire application should run locally using Docker Compose.

Required containers:

```text
1. FastAPI
2. MongoDB
3. Redis
4. Celery Worker
5. Celery Beat / Dispatcher
6. React Frontend
```

Example environment variables:

```env
APP_ENV=development
APP_SECRET_KEY=change-me
JWT_SECRET_KEY=change-me
JWT_EXPIRE_MINUTES=60

MONGODB_URL=mongodb://mongodb:27017
MONGODB_DATABASE=relayops

REDIS_URL=redis://redis:6379/0

CELERY_BROKER_URL=redis://redis:6379/1

ENCRYPTION_KEY=change-me

EMAIL_PROVIDER=resend
RESEND_API_KEY=
EMAIL_FROM=alerts@example.com

FRONTEND_URL=http://localhost:5173
```

Use separate environment variables for development and production.

Never commit `.env` files or real credentials.

Provide a complete `.env.example`.

The MongoDB service should use a persistent Docker volume.

---

# 15. Testing Requirements

Testing is important because reliability is the central feature of this project.

## Authentication Tests
- Register a new user.
- Reject duplicate email.
- Reject invalid passwords.
- Login successfully.
- Reject invalid JWT.
- Prevent access to another user's resources.

## Endpoint Tests
- Create endpoint.
- List endpoints.
- Update endpoint.
- Deactivate endpoint.
- Reject invalid URLs.
- Prevent cross-user access.
- Verify signing secret is never exposed again.

## Event Tests
- Publish an event.
- Match correct endpoints.
- Ignore inactive endpoints.
- Ignore endpoints subscribed to different events.
- Verify unmatched events are still persisted.
- Verify duplicate idempotency keys.
- Verify conflicting idempotency keys.

## Delivery Tests
- Successful HTTP 200 delivery.
- HTTP 400 response.
- HTTP 500 response.
- Connection timeout.
- Multiple delivery attempts.
- Concurrent worker execution.
- Delivery status transitions.

## Retry Tests
- Verify exponential backoff.
- Verify maximum retry attempts.
- Verify permanent failure moves to DLQ.
- Verify manual retry.
- Verify worker crash recovery.

## Incident Tests
- Create an incident after the failure threshold.
- Prevent duplicate open incidents.
- Resolve incident after recovery.
- Verify email notification is triggered.

## Email Tests
- Failure email.
- DLQ email.
- Recovery email.
- Notification preference handling.
- Duplicate notification prevention.
- Email provider failure handling.

Use mocks for external HTTP requests and email providers in automated tests.

---

# 16. Implementation Roadmap

Do not attempt to implement every module simultaneously.

Build in the following order.

## Phase 1: Foundation

- Set up FastAPI.
- Configure MongoDB.
- Configure Pydantic schemas.
- Set up application configuration.
- Create health-check API.
- Implement authentication.
- Implement user collection.

Deliverable: A working FastAPI application with registration and login.

## Phase 2: Endpoint Management

- Implement endpoint creation.
- Implement endpoint listing.
- Implement endpoint updates.
- Implement endpoint deactivation.
- Generate and store signing secrets.
- Implement endpoint validation.

Deliverable: Users can register their webhook URLs.

## Phase 3: Event Ingestion

- Implement event publishing.
- Implement idempotency.
- Implement event persistence.
- Implement endpoint matching.
- Create delivery documents.

Deliverable: Publishing an event creates the correct delivery records in MongoDB.

## Phase 4: Background Processing

- Configure Redis.
- Configure Celery.
- Create background workers.
- Implement outbound HTTP delivery.
- Record delivery attempts.
- Update delivery status.

Deliverable: RelayOps can successfully deliver events to registered HTTP endpoints.

## Phase 5: Retry and DLQ

- Implement exponential backoff.
- Implement retry scheduling.
- Implement maximum retry attempts.
- Implement DLQ status.
- Implement manual retry.
- Implement worker crash recovery and job reconciliation.

Deliverable: RelayOps can handle temporary and permanent delivery failures.

## Phase 6: Incidents and Emails

- Implement failure threshold.
- Create incidents.
- Integrate email provider.
- Send failure alerts.
- Send DLQ alerts.
- Detect recovery.
- Send recovery emails.

Deliverable: Users receive meaningful email notifications when their endpoints fail or recover.

## Phase 7: Analytics

- Implement MongoDB aggregation queries.
- Calculate success rate.
- Calculate average latency.
- Calculate event and delivery statistics.
- Implement time-series data.

Deliverable: Analytics APIs return accurate dashboard metrics.

## Phase 8: Frontend

- Create login and registration.
- Create dashboard.
- Create endpoint management.
- Create event history.
- Create delivery history.
- Create incident management.
- Create notification settings.

Deliverable: A complete but minimal user interface.

## Phase 9: Testing and Deployment

- Write automated tests.
- Configure Docker Compose.
- Add API documentation.
- Deploy backend and frontend.
- Configure production MongoDB and Redis.
- Add logging and health checks.
- Write the final README with architecture diagrams and example requests.

Deliverable: A publicly accessible, working project.

---

# 17. Non-Functional Requirements

The following engineering requirements must be considered.

| Requirement | Expected behavior |
|---|---|
| Asynchronous processing | Webhook delivery must not block API requests |
| Persistence | Events and deliveries must survive application restarts |
| Idempotency | Duplicate publishing requests must not create duplicate events |
| Concurrency | Multiple workers can process different deliveries simultaneously |
| Isolation | One endpoint failure must not block other endpoints |
| Retry | Failed requests must be retried according to policy |
| Recovery | Stuck deliveries must be recoverable |
| Observability | Every event and delivery must be traceable |
| Security | Prevent unauthorized access and SSRF |
| Scalability | Workers should be independently scalable |
| Data integrity | MongoDB remains the source of truth |

Important delivery guarantee:

The system should provide **at-least-once delivery**, not claim exactly-once HTTP delivery.

A worker may successfully send a request and crash before persisting the success response. In that case, the delivery may be attempted again.

Therefore:
- Send a stable delivery ID with every request.
- Allow receiving applications to deduplicate using that ID.
- Explain this behavior in the API documentation.

---

# 18. MVP Scope vs Future Enhancements

Do not over-engineer the first version.

## Must implement in MVP

- JWT authentication.
- Endpoint registration.
- Event subscriptions.
- Event ingestion.
- MongoDB persistence.
- Redis + Celery background processing.
- HTTP webhook delivery.
- HMAC signing.
- Delivery history.
- Exponential backoff.
- DLQ.
- Manual retry.
- Incident creation.
- Email alerts.
- Basic analytics.
- Minimal React dashboard.
- Docker Compose.

## Future enhancements

Only after the MVP works:

- AWS SQS as an alternative queue.
- AWS SNS for notification fan-out.
- CloudWatch integration.
- Prometheus and Grafana metrics.
- Multiple API keys per user.
- Per-endpoint rate limits.
- Configurable retry policies.
- Webhook replay over a selected time range.
- Payload filtering and transformation.
- Event schema versioning.
- Organization and team management.
- Usage-based billing.
- Distributed tracing.

---

# 19. Definition of Done

The project is considered complete only when the following scenario works end to end.

1. A user registers and logs into RelayOps.
2. The user registers two webhook endpoints.
3. The user subscribes both endpoints to `order.created`.
4. An external application publishes an `order.created` event.
5. RelayOps persists the event in MongoDB.
6. RelayOps creates two delivery records.
7. Celery workers receive jobs through Redis.
8. Both endpoints receive HTTP POST requests.
9. One endpoint responds with HTTP 200.
10. The second endpoint responds with HTTP 503.
11. RelayOps records both delivery attempts.
12. The failed delivery is automatically retried.
13. After exhausting the retry policy, it enters the DLQ.
14. An incident is created.
15. An email notification is sent to the owner.
16. The user can view the failed delivery and incident in the dashboard.
17. The user fixes the destination and manually retries.
18. The delivery succeeds.
19. The incident is marked resolved.
20. The recovery email is sent.
21. The analytics dashboard reflects the updated delivery statistics.

**This complete workflow is the primary acceptance test for the project.**

---

# 20. Instructions to the Coding Agent

You are implementing RelayOps, a backend-heavy webhook delivery platform.

Follow these instructions strictly:

1. Read and understand the complete architecture before writing code.
2. Do not generate the entire application in one response.
3. Implement one phase at a time, following the implementation roadmap.
4. Keep the backend modular and maintainable.
5. Use FastAPI, MongoDB, Redis and Celery as specified.
6. Use Pydantic for request and response validation.
7. Keep API routes thin and business logic inside service modules.
8. Use proper async MongoDB operations.
9. Use MongoDB indexes for frequently queried fields.
10. Ensure all database operations are scoped to the authenticated user.
11. Implement background processing independently of the frontend.
12. Never execute outbound webhook requests directly inside event ingestion APIs.
13. Persist events and deliveries before queueing jobs.
14. Implement job reconciliation and worker crash recovery.
15. Record every individual delivery attempt.
16. Ensure retry operations are concurrency-safe.
17. Never silently discard failed events.
18. Implement SSRF protection for outbound webhook URLs.
19. Implement email delivery as an independent background task.
20. Write tests alongside each module.
21. Do not introduce Kafka, Kubernetes or unnecessary microservices.
22. Do not add unnecessary frontend complexity.
23. Do not claim functionality is complete unless it has actually been implemented and tested.
24. Maintain API contracts and MongoDB schemas consistently throughout development.

### Working methodology

For every phase:

1. Explain what the phase accomplishes.
2. Identify the files that need to be created or modified.
3. Implement the code.
4. Explain how the components interact.
5. Provide commands to run the application.
6. Provide Postman requests or automated tests.
7. Verify the expected output.
8. Wait for confirmation before moving to the next major phase.

Start with **Phase 1: Foundation**.

Do not start implementing the frontend until the core backend workflows are working.

The primary objective is a working, reliable backend application that can be demonstrated end to end, not merely a collection of APIs.