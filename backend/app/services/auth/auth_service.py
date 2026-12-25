"""Authentication business logic for registration, login, refresh rotation, and logout."""

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings
from app.models.refresh_session import RefreshSessionDocument
from app.models.user import UserDocument, normalize_email
from app.schemas.auth import TokenResponse, UserLoginRequest, UserRegisterRequest, UserResponse
from app.services.auth.refresh_session_repository import RefreshSessionRepository
from app.services.auth.security import (
    BEARER_HEADERS,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
    hash_password,
    hash_token,
    verify_password,
    verify_token_hash,
)
from app.services.auth.user_repository import UserRepository


def _to_user_response(user: UserDocument) -> UserResponse:
    """Map an internal UserDocument to a public UserResponse without password hash."""
    if user.id is None:
        raise ValueError("User document is missing an ID.")
    return UserResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def _as_utc(value: datetime) -> datetime:
    """Normalize naive datetimes returned by MongoDB drivers to UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class AuthService:
    """Handles user registration, authentication, JWT issuance, refresh rotation, and logout."""

    def __init__(self, database: Database[dict[str, Any]] | None, settings: Settings) -> None:
        self.database = database
        self.settings = settings

    def _get_repository(self) -> UserRepository:
        """Return a UserRepository backed by the shared MongoDB database."""
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return UserRepository(self.database)

    def _get_session_repository(self) -> RefreshSessionRepository:
        """Return a RefreshSessionRepository backed by the shared MongoDB database."""
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return RefreshSessionRepository(self.database)

    def _issue_session_tokens(
        self,
        user: UserDocument,
        family_id: str | None = None,
    ) -> tuple[TokenResponse, str, str, int]:
        """Issue a short-lived access token and a hashed refresh session in MongoDB.

        Returns (TokenResponse, raw_refresh_token, refresh_token_id, refresh_expires_in_seconds).
        """
        if user.id is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to issue authentication token.",
            )

        access_token, access_expires_in, access_expires_at = create_access_token(
            subject=user.id,
            email=user.email,
            settings=self.settings,
        )
        raw_refresh, token_id, resolved_family, refresh_expires_in, refresh_expires_at = (
            create_refresh_token(
                subject=user.id,
                email=user.email,
                settings=self.settings,
                family_id=family_id,
            )
        )

        session_repo = self._get_session_repository()
        session_repo.create(
            RefreshSessionDocument(
                token_id=token_id,
                token_hash=hash_token(raw_refresh),
                user_id=user.id,
                family_id=resolved_family,
                expires_at=refresh_expires_at,
                created_at=datetime.now(timezone.utc),
            )
        )

        token_response = TokenResponse(
            access_token=access_token,
            token_type="bearer",
            expires_in=access_expires_in,
            expires_at=access_expires_at,
            user=_to_user_response(user),
        )
        return token_response, raw_refresh, token_id, refresh_expires_in

    def register_user(self, payload: UserRegisterRequest) -> UserResponse:
        """Register a new user with a bcrypt-hashed password."""
        repo = self._get_repository()
        normalized_email = normalize_email(str(payload.email))

        if repo.find_by_email(normalized_email) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        now = datetime.now(timezone.utc)
        user_doc = UserDocument(
            full_name=payload.full_name,
            email=normalized_email,
            hashed_password=hash_password(payload.password),
            created_at=now,
            updated_at=now,
        )

        try:
            created = repo.create(user_doc)
        except DuplicateKeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            ) from exc

        return _to_user_response(created)

    def login_user(self, payload: UserLoginRequest) -> tuple[TokenResponse, str, int]:
        """Authenticate a user and return (TokenResponse, raw_refresh_token, refresh_max_age)."""
        repo = self._get_repository()
        normalized_email = normalize_email(str(payload.email))
        user = repo.find_by_email(normalized_email)

        if user is None or not verify_password(payload.password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
                headers=BEARER_HEADERS,
            )

        token_response, raw_refresh, _token_id, refresh_expires_in = self._issue_session_tokens(user)
        return token_response, raw_refresh, refresh_expires_in

    def refresh_session(self, raw_refresh_token: str | None) -> tuple[TokenResponse, str, int]:
        """Validate and rotate a refresh token, issuing a new access + refresh pair."""
        if not raw_refresh_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token is missing. Please sign in again.",
                headers=BEARER_HEADERS,
            )

        payload = decode_refresh_token(raw_refresh_token, self.settings)
        token_id = payload["jti"]
        user_id = payload["sub"]

        session_repo = self._get_session_repository()
        session = session_repo.find_by_token_id(token_id)
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh session not found. Please sign in again.",
                headers=BEARER_HEADERS,
            )

        if session.user_id != user_id or not verify_token_hash(
            raw_refresh_token, session.token_hash
        ):
            session_repo.revoke_family(session.family_id)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token. Please sign in again.",
                headers=BEARER_HEADERS,
            )

        now = datetime.now(timezone.utc)
        if session.revoked:
            # Reuse of an already-rotated/revoked refresh token revokes the whole family.
            session_repo.revoke_family(session.family_id, now=now)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token has been revoked. Please sign in again.",
                headers=BEARER_HEADERS,
            )

        if _as_utc(session.expires_at) <= now:
            session_repo.revoke_by_token_id(session.token_id, now=now)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token has expired. Please sign in again.",
                headers=BEARER_HEADERS,
            )

        user_repo = self._get_repository()
        user = user_repo.find_by_id(user_id)
        if user is None:
            session_repo.revoke_family(session.family_id, now=now)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account not found. Please sign in again.",
                headers=BEARER_HEADERS,
            )

        token_response, new_raw_refresh, new_token_id, refresh_expires_in = (
            self._issue_session_tokens(user, family_id=session.family_id)
        )
        rotated = session_repo.revoke_and_replace(
            token_id=session.token_id,
            replaced_by_token_id=new_token_id,
            now=now,
        )
        if not rotated:
            # Another concurrent request already rotated/revoked this token.
            session_repo.revoke_family(session.family_id, now=now)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token has already been used. Please sign in again.",
                headers=BEARER_HEADERS,
            )

        return token_response, new_raw_refresh, refresh_expires_in

    def logout_session(self, raw_refresh_token: str | None) -> None:
        """Revoke the active refresh session (and family) on logout without leaking token info."""
        if not raw_refresh_token or self.database is None:
            return
        try:
            payload = decode_refresh_token(raw_refresh_token, self.settings)
        except HTTPException:
            return
        token_id = payload.get("jti")
        if not isinstance(token_id, str) or not token_id:
            return
        session_repo = self._get_session_repository()
        session = session_repo.find_by_token_id(token_id)
        if session is not None and verify_token_hash(raw_refresh_token, session.token_hash):
            session_repo.revoke_family(session.family_id)

    def get_authenticated_user(self, token: str) -> UserResponse:
        """Validate a JWT access token and return the corresponding user profile."""
        payload = decode_access_token(token, self.settings)
        user_id = payload["sub"]

        repo = self._get_repository()
        user = repo.find_by_id(user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token.",
                headers=BEARER_HEADERS,
            )

        return _to_user_response(user)
