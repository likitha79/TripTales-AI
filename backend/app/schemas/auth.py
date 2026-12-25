"""Pydantic schemas for user authentication endpoints."""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.user import normalize_email

MAX_BCRYPT_PASSWORD_BYTES = 72


class UserRegisterRequest(BaseModel):
    """Request payload for registering a new user account."""

    full_name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=MAX_BCRYPT_PASSWORD_BYTES)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank names."""
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must contain at least 2 non-space characters.")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def normalize_register_email(cls, value: object) -> object:
        """Normalize email strings before validation."""
        if isinstance(value, str):
            return normalize_email(value)
        return value

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        """Ensure password fits within bcrypt's 72-byte UTF-8 limit."""
        if len(value.encode("utf-8")) > MAX_BCRYPT_PASSWORD_BYTES:
            raise ValueError("Password must not exceed 72 UTF-8 bytes.")
        return value


class UserLoginRequest(BaseModel):
    """Request payload for authenticating an existing user."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_login_email(cls, value: object) -> object:
        """Normalize email strings before validation."""
        if isinstance(value, str):
            return normalize_email(value)
        return value


class UserResponse(BaseModel):
    """Public user profile returned by the API (never includes password hash)."""

    id: str
    full_name: str
    email: EmailStr
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    """JWT access token response returned after successful login."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    expires_at: datetime
    user: UserResponse
