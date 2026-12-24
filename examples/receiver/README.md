# Sample Webhook Receiver

A minimal local FastAPI server to test live RelayOps webhook deliveries.

## Run locally

1. Set `ALLOW_LOCAL_WEBHOOK_URLS=true` in the root `.env` (development only).
2. Start this receiver on port `9000` using the backend virtualenv:

```bash
cd /home/karthikeyan/Documents/FullStack
backend/.venv/bin/uvicorn examples.receiver.main:app --host 127.0.0.1 --port 9000
```

Optionally verify HMAC signatures or simulate `503` failures:

```bash
WEBHOOK_SIGNING_SECRET="whsec_..." backend/.venv/bin/uvicorn examples.receiver.main:app --host 127.0.0.1 --port 9000
SIMULATE_FAILURE=true backend/.venv/bin/uvicorn examples.receiver.main:app --host 127.0.0.1 --port 9000
```

3. Register `http://127.0.0.1:9000/webhooks` in RelayOps (`POST /api/v1/endpoints`).
