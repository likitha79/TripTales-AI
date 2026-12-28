"""Authentication API routes with HttpOnly refresh cookies and rotation."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.controllers.auth_controller import (
    get_current_user_profile,
    login_user,
    logout_user_session,
    refresh_user_session,
    register_user,
)
from app.core.config import Settings, get_settings
from app.schemas.auth import TokenResponse, UserLoginRequest, UserRegisterRequest, UserResponse
from app.services.auth.auth_service import AuthService
from app.services.auth.dependencies import get_auth_service, get_current_user
from app.utils.metrics import record_login_attempt

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _verify_csrf_origin(request: Request, settings: Settings) -> None:
    """Reject cross-origin cookie-authenticated state-changing requests."""
    origin = request.headers.get("origin")
    if not origin:
        return
    allowed = {o.rstrip("/") for o in settings.cors_origins_list}
    if origin.rstrip("/") not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-origin request rejected.",
        )


def _set_refresh_cookie(
    response: Response,
    refresh_token: str,
    max_age_seconds: int,
    settings: Settings,
) -> None:
    """Attach the refresh token in an HttpOnly cookie (never exposed to JS)."""
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=max_age_seconds,
        httponly=True,
        secure=settings.effective_refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path=settings.refresh_cookie_path,
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    """Clear the HttpOnly refresh token cookie."""
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=settings.refresh_cookie_path,
        httponly=True,
        secure=settings.effective_refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(
    payload: UserRegisterRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """Create a new user account with a bcrypt-hashed password."""
    return register_user(payload, auth_service)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Log in and obtain a JWT access token + HttpOnly refresh cookie",
)
def login(
    payload: UserLoginRequest,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate user credentials, issue a short-lived access token, and set refresh cookie."""
    try:
        token_response, raw_refresh, refresh_max_age = login_user(payload, auth_service)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            record_login_attempt("failure")
        raise
    _set_refresh_cookie(response, raw_refresh, refresh_max_age, settings)
    record_login_attempt("success")
    return token_response


@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate refresh token cookie and issue a fresh access token",
)
def refresh(
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Validate the HttpOnly refresh cookie, rotate it server-side, and return a new access token."""
    _verify_csrf_origin(request, settings)
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    try:
        token_response, new_refresh, refresh_max_age = refresh_user_session(
            raw_refresh, auth_service
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            _clear_refresh_cookie(response, settings)
        raise
    _set_refresh_cookie(response, new_refresh, refresh_max_age, settings)
    return token_response


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Revoke refresh session and clear refresh cookie",
)
def logout(
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Revoke the server-side refresh session and clear the HttpOnly refresh cookie."""
    _verify_csrf_origin(request, settings)
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    logout_user_session(raw_refresh, auth_service)
    _clear_refresh_cookie(response, settings)
    return {"detail": "Logged out successfully."}


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get the authenticated user profile",
)
def read_current_user(
    current_user: UserResponse = Depends(get_current_user),
) -> UserResponse:
    """Return the profile of the currently authenticated user."""
    return get_current_user_profile(current_user)
