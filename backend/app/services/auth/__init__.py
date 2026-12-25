"""Authentication service module."""

from app.services.auth.auth_service import AuthService
from app.services.auth.dependencies import get_auth_service, get_current_user
from app.services.auth.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services.auth.user_repository import UserRepository, ensure_user_indexes

__all__ = [
    "AuthService",
    "UserRepository",
    "create_access_token",
    "decode_access_token",
    "ensure_user_indexes",
    "get_auth_service",
    "get_current_user",
    "hash_password",
    "verify_password",
]
