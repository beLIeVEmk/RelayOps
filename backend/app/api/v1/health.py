"""Health-check API endpoint."""

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.database import db_manager
from app.utils.datetime import format_iso_utc, utc_now
from app.utils.response import error_response, success_response

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Check API and database health")
async def health_check() -> JSONResponse:
    """Verify that the application and MongoDB connection are healthy."""
    db_ok = await db_manager.ping()
    timestamp = format_iso_utc(utc_now())
    if not db_ok:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=error_response(
                code="DATABASE_UNAVAILABLE",
                message="Database health check failed",
            ),
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=success_response(
            data={
                "status": "healthy",
                "database": "connected",
                "timestamp": timestamp,
            }
        ),
    )
