"""Sample local webhook receiver for end-to-end testing with RelayOps."""

import hashlib
import hmac
import os

from fastapi import FastAPI, Header, HTTPException, Request, status

app = FastAPI(title="RelayOps Sample Webhook Receiver")


@app.post("/webhooks")
async def receive_webhook(
    request: Request,
    x_relayops_event: str | None = Header(default=None),
    x_relayops_delivery: str | None = Header(default=None),
    x_relayops_signature: str | None = Header(default=None),
) -> dict[str, str]:
    """Verify optional HMAC signature and log received webhook payloads."""
    raw_body = await request.body()
    secret = os.getenv("WEBHOOK_SIGNING_SECRET", "")

    if secret:
        expected = "sha256=" + hmac.new(
            secret.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        if not x_relayops_signature or not hmac.compare_digest(expected, x_relayops_signature):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-RelayOps-Signature",
            )

    if os.getenv("SIMULATE_FAILURE", "").lower() == "true":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Simulated receiver outage",
        )

    print(
        f"[Receiver] event={x_relayops_event} delivery={x_relayops_delivery} "
        f"sig={x_relayops_signature} body={raw_body.decode('utf-8')}"
    )
    return {"status": "received"}
