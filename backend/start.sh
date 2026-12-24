#!/bin/sh
set -e

# Run Celery worker (single process to fit free-tier RAM) and Beat in the background
celery -A app.workers.celery_app worker --loglevel=info --concurrency=1 &
WORKER_PID=$!

celery -A app.workers.celery_app beat --loglevel=info &
BEAT_PID=$!

cleanup() {
    kill "$WORKER_PID" "$BEAT_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

# Start FastAPI bound to the platform-assigned PORT (default 8000)
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
