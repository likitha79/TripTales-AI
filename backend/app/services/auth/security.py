"""Password hashing (bcrypt) and JWT token helpers."""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import bcrypt
import jwt
from fastapi import HTTPException, status

from app.core.config import Settings

MAX_BCRYPT_PASSWORD_BYTES = 72
BEARER_HEADERS = {"WWW-Authenticate": "Bearer"}


def _require_jwt_secret(settings: Settings) -> str:
    """Return the configured JWT signing secret or fail safely with HTTP 500."""
    secret = settings.jwt_secret_key
    if not secret or not secret.strip():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="JWT authentication is not configured.",
        )
    return secret


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password with bcrypt."""
    password_bytes = plain_password.encode("utf-8")
    if len(password_bytes) > MAX_BCRYPT_PASSWORD_BYTES:
        raise ValueError("Password must not exceed 72 UTF-8 bytes.")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against its bcrypt hash."""
    password_bytes = plain_password.encode("utf-8")
    if len(password_bytes) > MAX_BCRYPT_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(password_bytes, hashed_password.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    subject: str,
    email: str,
    settings: Settings,
) -> tuple[str, int, datetime]:
    """Create a signed JWT access token and return (token, expires_in_seconds, expires_at)."""
    secret = _require_jwt_secret(settings)
    now = datetime.now(timezone.utc)
    expires_delta = timedelta(minutes=settings.jwt_access_token_expire_minutes)
    expires_at = now + expires_delta
    expires_in = int(expires_delta.total_seconds())

    payload: dict[str, Any] = {
        "sub": subject,
        "email": email,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)
    return token, expires_in, expires_at


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a signed JWT access token."""
    secret = _require_jwt_secret(settings)
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
            headers=BEARER_HEADERS,
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers=BEARER_HEADERS,
        ) from exc

    subject = payload.get("sub")
    if payload.get("type") != "access" or not isinstance(subject, str) or not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers=BEARER_HEADERS,
        )

    return payload


def hash_token(raw_token: str) -> str:
    """Return a SHA-256 hex digest of a token so plaintext tokens are never persisted."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_token_hash(raw_token: str, expected_hash: str) -> bool:
    """Constant-time comparison between a token and its stored SHA-256 digest."""
    return hmac.compare_digest(hash_token(raw_token), expected_hash)


def create_refresh_token(
    subject: str,
    email: str,
    settings: Settings,
    family_id: str | None = None,
) -> tuple[str, str, str, int, datetime]:
    """Create a signed JWT refresh token.

    Returns (token, token_id_jti, family_id, expires_in_seconds, expires_at).
    """
    secret = _require_jwt_secret(settings)
    now = datetime.now(timezone.utc)
    expires_delta = timedelta(days=settings.jwt_refresh_token_expire_days)
    expires_at = now + expires_delta
    expires_in = int(expires_delta.total_seconds())
    token_id = uuid4().hex
    resolved_family = family_id or uuid4().hex

    payload: dict[str, Any] = {
        "sub": subject,
        "email": email,
        "type": "refresh",
        "jti": token_id,
        "fam": resolved_family,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)
    return token, token_id, resolved_family, expires_in, expires_at


def decode_refresh_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a signed JWT refresh token (signature, exp, type, jti)."""
    secret = _require_jwt_secret(settings)
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "jti", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired. Please sign in again.",
            headers=BEARER_HEADERS,
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
            headers=BEARER_HEADERS,
        ) from exc

    subject = payload.get("sub")
    token_id = payload.get("jti")
    if (
        payload.get("type") != "refresh"
        or not isinstance(subject, str)
        or not subject
        or not isinstance(token_id, str)
        or not token_id
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
            headers=BEARER_HEADERS,
        )

    return payload
