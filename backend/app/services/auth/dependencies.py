"""Reusable FastAPI dependencies for JWT authentication."""

from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.schemas.auth import UserResponse
from app.services.auth.auth_service import AuthService
from app.services.auth.security import BEARER_HEADERS

bearer_scheme = HTTPBearer(auto_error=False)


def get_auth_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    """Provide an AuthService bound to the shared MongoDB database and settings."""
    return AuthService(database=database, settings=settings)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Verify the Bearer JWT token and return the authenticated user profile."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is missing.",
            headers=BEARER_HEADERS,
        )

    return auth_service.get_authenticated_user(credentials.credentials)
