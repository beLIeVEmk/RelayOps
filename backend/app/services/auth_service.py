"""Authentication service for registration, login, and profile retrieval."""

from typing import Any

from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.config import Settings, get_settings
from app.core.exceptions import ConflictException, UnauthorizedException
from app.core.security import (
    create_access_token,
    hash_password,
    needs_password_rehash,
    verify_password,
)
from app.models.user import (
    create_user,
    find_user_by_email,
    find_user_by_id,
    update_user_password_hash,
)
from app.schemas.auth import (
    CurrentUserData,
    LoginData,
    LoginRequest,
    LoginUserData,
    RegisterRequest,
    RegisterUserData,
)
from app.utils.datetime import format_iso_utc


async def register_user(db: AsyncDatabase, payload: RegisterRequest) -> RegisterUserData:
    """Register a new user account, ensuring email uniqueness and Argon2 hashing."""
    existing = await find_user_by_email(db, payload.email)
    if existing is not None:
        raise ConflictException(
            message="An account with this email already exists",
            code="EMAIL_ALREADY_EXISTS",
        )

    password_hash = hash_password(payload.password)
    try:
        user_doc = await create_user(
            db,
            name=payload.name,
            email=payload.email,
            password_hash=password_hash,
        )
    except DuplicateKeyError as exc:
        raise ConflictException(
            message="An account with this email already exists",
            code="EMAIL_ALREADY_EXISTS",
        ) from exc

    return RegisterUserData(
        user_id=str(user_doc["_id"]),
        name=user_doc["name"],
        email=user_doc["email"],
    )


async def authenticate_user(
    db: AsyncDatabase,
    payload: LoginRequest,
    settings: Settings | None = None,
) -> LoginData:
    """Verify credentials and issue a signed JWT access token."""
    user_doc = await find_user_by_email(db, payload.email)
    if user_doc is None or not verify_password(payload.password, user_doc["password_hash"]):
        raise UnauthorizedException(
            message="Invalid email or password",
            code="INVALID_CREDENTIALS",
        )

    if needs_password_rehash(user_doc["password_hash"]):
        await update_user_password_hash(db, user_doc["_id"], hash_password(payload.password))

    user_id = str(user_doc["_id"])
    cfg = settings or get_settings()
    access_token, expires_in = create_access_token(
        user_id=user_id,
        email=user_doc["email"],
        settings=cfg,
    )

    return LoginData(
        access_token=access_token,
        token_type="bearer",
        expires_in=expires_in,
        user=LoginUserData(
            id=user_id,
            name=user_doc["name"],
            email=user_doc["email"],
        ),
    )


async def get_authenticated_user(db: AsyncDatabase, user_id: str) -> dict[str, Any]:
    """Fetch the authenticated user document or raise UnauthorizedException."""
    user_doc = await find_user_by_id(db, user_id)
    if user_doc is None:
        raise UnauthorizedException(
            message="Authenticated user not found",
            code="INVALID_TOKEN",
        )
    return user_doc


def build_current_user_profile(user_doc: dict[str, Any]) -> CurrentUserData:
    """Map a user document into the public CurrentUserData schema."""
    return CurrentUserData(
        id=str(user_doc["_id"]),
        name=user_doc["name"],
        email=user_doc["email"],
        created_at=format_iso_utc(user_doc["created_at"]),
    )
