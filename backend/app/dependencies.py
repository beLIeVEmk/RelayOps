"""FastAPI shared dependencies for database and authenticated user injection."""

from typing import Any

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.core.exceptions import UnauthorizedException
from app.core.security import decode_access_token
from app.database import get_db
from app.services.auth_service import get_authenticated_user

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Extract and validate Bearer JWT, returning the authenticated user document."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedException(
            message="Missing or invalid authorization header",
            code="UNAUTHORIZED",
        )

    payload = decode_access_token(credentials.credentials, settings=settings)
    return await get_authenticated_user(db, payload["sub"])
