"""Pydantic schemas for authentication requests and responses."""

from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    """Payload for POST /api/v1/auth/register."""

    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Name must not be empty")
        return stripped

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class LoginRequest(BaseModel):
    """Payload for POST /api/v1/auth/login."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class RegisterUserData(BaseModel):
    """User summary returned after registration."""

    user_id: str
    name: str
    email: str


class LoginUserData(BaseModel):
    """User summary embedded inside login response."""

    id: str
    name: str
    email: str


class LoginData(BaseModel):
    """Token and user payload returned on login."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: LoginUserData


class CurrentUserData(BaseModel):
    """Authenticated user profile returned by GET /api/v1/auth/me."""

    id: str
    name: str
    email: str
    created_at: str
