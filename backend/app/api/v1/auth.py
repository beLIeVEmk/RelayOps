"""Authentication API routes."""

from typing import Any

from fastapi import APIRouter, Depends, status
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings, get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.auth_service import (
    authenticate_user,
    build_current_user_profile,
    register_user,
)
from app.utils.response import success_response

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register a new RelayOps user",
)
async def register(
    payload: RegisterRequest,
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Create a new user account."""
    user_data = await register_user(db, payload)
    return success_response(
        message="Account created successfully",
        data=user_data.model_dump(),
    )


@router.post(
    "/login",
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and issue JWT access token",
)
async def login(
    payload: LoginRequest,
    db: AsyncDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Verify credentials and return a JWT access token."""
    login_data = await authenticate_user(db, payload, settings=settings)
    return success_response(
        message="Login successful",
        data=login_data.model_dump(),
    )


@router.get(
    "/me",
    status_code=status.HTTP_200_OK,
    summary="Get authenticated user profile",
)
async def get_me(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the currently authenticated user's profile."""
    profile = build_current_user_profile(current_user)
    return success_response(data=profile.model_dump())
