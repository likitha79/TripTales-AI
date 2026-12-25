"""Controller functions for authentication endpoints."""

from app.schemas.auth import TokenResponse, UserLoginRequest, UserRegisterRequest, UserResponse
from app.services.auth.auth_service import AuthService


def register_user(payload: UserRegisterRequest, auth_service: AuthService) -> UserResponse:
    """Coordinate user registration."""
    return auth_service.register_user(payload)


def login_user(
    payload: UserLoginRequest, auth_service: AuthService
) -> tuple[TokenResponse, str, int]:
    """Coordinate user login, access token issuance, and refresh session creation."""
    return auth_service.login_user(payload)


def refresh_user_session(
    raw_refresh_token: str | None, auth_service: AuthService
) -> tuple[TokenResponse, str, int]:
    """Coordinate refresh token validation, rotation, and access token renewal."""
    return auth_service.refresh_session(raw_refresh_token)


def logout_user_session(raw_refresh_token: str | None, auth_service: AuthService) -> None:
    """Coordinate refresh session revocation on logout."""
    auth_service.logout_session(raw_refresh_token)


def get_current_user_profile(current_user: UserResponse) -> UserResponse:
    """Return the authenticated user's profile."""
    return current_user
