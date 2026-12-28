"""Unit and integration tests for the User Authentication module (mocked MongoDB)."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import jwt
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.refresh_session import REFRESH_SESSIONS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.auth.refresh_session_repository import ensure_refresh_session_indexes
from app.services.auth.security import hash_password, hash_token, verify_password
from app.services.auth.user_repository import EMAIL_UNIQUE_INDEX_NAME, ensure_user_indexes
from main import create_app

TEST_JWT_SECRET = "unit-test-jwt-secret-key-do-not-use-in-prod-12345"


class FakeInsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class FakeUsersCollection:
    """In-memory mock mimicking PyMongo's users collection with unique email constraint."""

    def __init__(self) -> None:
        self.docs: dict[ObjectId, dict[str, Any]] = {}
        self.indexes: list[dict[str, Any]] = []
        self.unique_email_index = False

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        name = kwargs.get("name", "index")
        self.indexes.append({"keys": keys, "kwargs": kwargs})
        if keys == [("email", ASCENDING)] and kwargs.get("unique") is True:
            self.unique_email_index = True
        return name

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def insert_one(self, document: dict[str, Any]) -> FakeInsertOneResult:
        if any(doc["email"] == document["email"] for doc in self.docs.values()):
            raise DuplicateKeyError("duplicate key error on email")
        oid = ObjectId()
        stored = dict(document)
        stored["_id"] = oid
        self.docs[oid] = stored
        return FakeInsertOneResult(oid)


class FakeUpdateResult:
    def __init__(self, modified_count: int) -> None:
        self.modified_count = modified_count


class FakeRefreshSessionsCollection:
    """In-memory mock mimicking PyMongo's refresh_sessions collection."""

    def __init__(self) -> None:
        self.docs: dict[ObjectId, dict[str, Any]] = {}
        self.indexes: list[dict[str, Any]] = []

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        name = kwargs.get("name", "index")
        self.indexes.append({"keys": keys, "kwargs": kwargs})
        return name

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def insert_one(self, document: dict[str, Any]) -> FakeInsertOneResult:
        if any(doc["token_id"] == document["token_id"] for doc in self.docs.values()):
            raise DuplicateKeyError("duplicate key error on token_id")
        oid = ObjectId()
        stored = dict(document)
        stored["_id"] = oid
        self.docs[oid] = stored
        return FakeInsertOneResult(oid)

    def update_one(self, query: dict[str, Any], update: dict[str, Any]) -> FakeUpdateResult:
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                if "$set" in update:
                    self.docs[oid].update(update["$set"])
                return FakeUpdateResult(1)
        return FakeUpdateResult(0)

    def update_many(self, query: dict[str, Any], update: dict[str, Any]) -> FakeUpdateResult:
        modified = 0
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                if "$set" in update:
                    self.docs[oid].update(update["$set"])
                modified += 1
        return FakeUpdateResult(modified)


class FakeDatabase:
    """Minimal in-memory mock of a PyMongo Database."""

    def __init__(self) -> None:
        self.users = FakeUsersCollection()
        self.refresh_sessions = FakeRefreshSessionsCollection()

    def __getitem__(self, name: str) -> Any:
        if name == USERS_COLLECTION:
            return self.users
        if name == REFRESH_SESSIONS_COLLECTION:
            return self.refresh_sessions
        if name == "social_posts":
            return self.refresh_sessions
        raise KeyError(f"Unexpected collection: {name}")


def _auth_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "mongodb_uri": None,
        "jwt_secret_key": TEST_JWT_SECRET,
        "jwt_algorithm": "HS256",
        "jwt_access_token_expire_minutes": 30,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def auth_settings() -> Settings:
    return _auth_settings()


@pytest.fixture
def auth_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    auth_settings: Settings,
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by an in-memory mocked MongoDB database."""
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: auth_settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: auth_settings)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: auth_settings
    app.dependency_overrides[get_database] = lambda: fake_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        mongodb_manager.close()
        get_settings.cache_clear()


def _register_sample_user(
    client: TestClient,
    full_name: str = "Aria Traveler",
    email: str = "Aria.Traveler@Example.com",
    password: str = "StrongPass!23",
) -> dict[str, Any]:
    response = client.post(
        "/api/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )
    assert response.status_code == 201
    return response.json()


def test_ensure_user_indexes_creates_unique_email_index(fake_db: FakeDatabase) -> None:
    """ensure_user_indexes should create a unique ascending index on email."""
    index_name = ensure_user_indexes(fake_db)  # type: ignore[arg-type]

    assert index_name == EMAIL_UNIQUE_INDEX_NAME
    assert fake_db.users.unique_email_index is True


def test_register_success_hashes_password_and_normalizes_email(
    auth_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Registration should normalize email, hash password with bcrypt, and omit password."""
    raw_password = "MySecurePassword!99"
    payload = _register_sample_user(
        auth_client,
        full_name="  Aria Traveler  ",
        email="  Aria.Traveler@Example.COM  ",
        password=raw_password,
    )

    assert payload["full_name"] == "Aria Traveler"
    assert payload["email"] == "aria.traveler@example.com"
    assert "id" in payload
    assert "created_at" in payload
    assert "updated_at" in payload
    assert "password" not in payload
    assert "hashed_password" not in payload

    stored = fake_db.users.find_one({"email": "aria.traveler@example.com"})
    assert stored is not None
    assert stored["hashed_password"] != raw_password
    assert stored["hashed_password"].startswith("$2")
    assert verify_password(raw_password, stored["hashed_password"]) is True


def test_register_duplicate_email_returns_conflict(auth_client: TestClient) -> None:
    """Registering with an existing email (case-insensitive) should return 409."""
    _register_sample_user(auth_client, email="explorer@example.com")

    response = auth_client.post(
        "/api/auth/register",
        json={
            "full_name": "Second Explorer",
            "email": "EXPLORER@example.com",
            "password": "AnotherPassword!2",
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "An account with this email already exists."


def test_register_handles_duplicate_key_error_race_condition(
    auth_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """DuplicateKeyError during insert should still map cleanly to 409."""
    with patch.object(
        fake_db.users,
        "insert_one",
        side_effect=DuplicateKeyError("duplicate email"),
    ):
        response = auth_client.post(
            "/api/auth/register",
            json={
                "full_name": "Race User",
                "email": "race@example.com",
                "password": "ValidPassword!1",
            },
        )

    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"full_name": "   ", "email": "a@example.com", "password": "ValidPassword!1"},
        {"full_name": "Valid Name", "email": "not-an-email", "password": "ValidPassword!1"},
        {"full_name": "Valid Name", "email": "a@example.com", "password": "abc123"},
        {"full_name": "Valid Name", "email": "a@example.com", "password": "x" * 73},
    ],
)
def test_register_validation_rejects_invalid_inputs(
    auth_client: TestClient,
    payload: dict[str, str],
) -> None:
    """Invalid registration payloads should fail validation with 422 without echoing passwords."""
    response = auth_client.post("/api/auth/register", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["detail"] == "Validation error"
    assert payload["password"] not in response.text
    for error in body["errors"]:
        if "password" in error.get("loc", []):
            assert "input" not in error


def test_login_success_returns_signed_jwt_and_expiration(
    auth_client: TestClient,
    auth_settings: Settings,
) -> None:
    """Valid credentials should return a signed Bearer JWT with expiration info."""
    user = _register_sample_user(
        auth_client,
        email="nomad@example.com",
        password="CorrectPassword!1",
    )

    response = auth_client.post(
        "/api/auth/login",
        json={"email": "NOMAD@example.com", "password": "CorrectPassword!1"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 30 * 60
    assert "expires_at" in data
    assert data["user"]["id"] == user["id"]
    assert data["user"]["email"] == "nomad@example.com"
    assert "hashed_password" not in data["user"]
    assert "password" not in data["user"]

    decoded = jwt.decode(
        data["access_token"],
        auth_settings.jwt_secret_key or "",
        algorithms=[auth_settings.jwt_algorithm],
    )
    assert decoded["sub"] == user["id"]
    assert decoded["email"] == "nomad@example.com"
    assert decoded["type"] == "access"
    assert decoded["exp"] > decoded["iat"]


def test_login_incorrect_password_returns_401(auth_client: TestClient) -> None:
    """Wrong password should return 401 without revealing account details."""
    _register_sample_user(
        auth_client,
        email="nomad@example.com",
        password="CorrectPassword!1",
    )

    response = auth_client.post(
        "/api/auth/login",
        json={"email": "nomad@example.com", "password": "WrongPassword!9"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."
    assert response.headers.get("www-authenticate") == "Bearer"


def test_login_unknown_email_returns_401(auth_client: TestClient) -> None:
    """Unknown email should return the same generic 401 message."""
    response = auth_client.post(
        "/api/auth/login",
        json={"email": "ghost@example.com", "password": "AnyPassword!1"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."


def test_me_returns_authenticated_user_profile(auth_client: TestClient) -> None:
    """GET /api/auth/me should return the profile matching the valid Bearer token."""
    user = _register_sample_user(
        auth_client,
        full_name="Maya Lin",
        email="maya@example.com",
        password="MayaPassword!1",
    )
    login_resp = auth_client.post(
        "/api/auth/login",
        json={"email": "maya@example.com", "password": "MayaPassword!1"},
    )
    token = login_resp.json()["access_token"]

    response = auth_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    profile = response.json()
    assert profile == user
    assert "hashed_password" not in profile


def test_me_missing_token_returns_401(auth_client: TestClient) -> None:
    """GET /api/auth/me without Authorization header should return 401."""
    response = auth_client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication token is missing."
    assert response.headers.get("www-authenticate") == "Bearer"


def test_me_invalid_token_returns_401(auth_client: TestClient) -> None:
    """Malformed tokens and tokens signed with the wrong key should return 401."""
    bad_signed = jwt.encode(
        {
            "sub": str(ObjectId()),
            "email": "fake@example.com",
            "type": "access",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
        },
        "completely-wrong-secret-key-for-testing-12345",
        algorithm="HS256",
    )

    for token in ("not-a-valid-jwt", bad_signed):
        response = auth_client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid authentication token."


def test_me_expired_token_returns_401(
    auth_client: TestClient,
    auth_settings: Settings,
) -> None:
    """Expired JWT tokens should be rejected with a clear 401 error."""
    user = _register_sample_user(auth_client, email="expired@example.com")
    expired_time = datetime.now(timezone.utc) - timedelta(minutes=5)
    expired_token = jwt.encode(
        {
            "sub": user["id"],
            "email": user["email"],
            "type": "access",
            "iat": int((expired_time - timedelta(minutes=30)).timestamp()),
            "exp": int(expired_time.timestamp()),
        },
        auth_settings.jwt_secret_key or "",
        algorithm=auth_settings.jwt_algorithm,
    )

    response = auth_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication token has expired."


def test_me_deleted_user_returns_401(
    auth_client: TestClient,
    auth_settings: Settings,
) -> None:
    """A valid token referencing a nonexistent user should return 401."""
    orphan_token = jwt.encode(
        {
            "sub": str(ObjectId()),
            "email": "deleted@example.com",
            "type": "access",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
        },
        auth_settings.jwt_secret_key or "",
        algorithm=auth_settings.jwt_algorithm,
    )

    response = auth_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {orphan_token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid authentication token."


def test_auth_returns_503_when_database_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Auth endpoints should return 503 when MongoDB is not configured."""
    settings = _auth_settings()
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)

    try:
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_database] = lambda: None
        with TestClient(app) as client:
            response = client.post(
                "/api/auth/register",
                json={
                    "full_name": "Offline User",
                    "email": "offline@example.com",
                    "password": "ValidPassword!1",
                },
            )
    finally:
        mongodb_manager.close()
        get_settings.cache_clear()

    assert response.status_code == 503
    assert response.json()["detail"] == "Database service is unavailable."


def test_login_returns_500_when_jwt_secret_missing(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
) -> None:
    """Issuing tokens without JWT_SECRET_KEY should fail safely with 500."""
    settings = _auth_settings(jwt_secret_key=None)
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)

    fake_db.users.insert_one(
        {
            "full_name": "No Secret User",
            "email": "nosecret@example.com",
            "hashed_password": hash_password("ValidPassword!1"),
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )

    try:
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_database] = lambda: fake_db
        with TestClient(app) as client:
            response = client.post(
                "/api/auth/login",
                json={"email": "nosecret@example.com", "password": "ValidPassword!1"},
            )
    finally:
        mongodb_manager.close()
        get_settings.cache_clear()

    assert response.status_code == 500
    assert response.json()["detail"] == "JWT authentication is not configured."


def test_lifespan_ensures_user_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
) -> None:
    """FastAPI lifespan should ensure the unique email index after DB connect."""
    settings = _auth_settings(mongodb_uri="mongodb+srv://mock:mock@cluster.local/")
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)

    mock_connect = MagicMock(return_value=True)
    mock_get_db = MagicMock(return_value=fake_db)
    with (
        patch.object(mongodb_manager, "connect", mock_connect),
        patch.object(mongodb_manager, "get_database", mock_get_db),
        patch.object(mongodb_manager, "close"),
        patch("main.ensure_trip_indexes"),
        patch("main.ensure_memory_indexes"),
        patch("main.ensure_image_analysis_indexes"),
        patch("main.ensure_organization_indexes"),
        patch("main.ensure_highlight_indexes"),
        patch("main.ensure_location_indexes"),
        patch("main.ensure_story_indexes"),
        patch("main.ensure_journal_indexes"),
        patch("main.ensure_embedding_indexes"),
    ):
        app = create_app()
        with TestClient(app):
            assert fake_db.users.unique_email_index is True

    get_settings.cache_clear()


# --- Refresh Token Rotation, Revocation, Cookies & CSRF Tests ---


def _login_and_get_cookie(
    client: TestClient,
    email: str = "aria.traveler@example.com",
    password: str = "StrongPass!23",
) -> tuple[dict[str, Any], str]:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    cookie = response.cookies.get("triptales_refresh_token")
    assert cookie is not None
    return response.json(), cookie


def test_ensure_refresh_session_indexes(fake_db: FakeDatabase) -> None:
    created = ensure_refresh_session_indexes(fake_db)  # type: ignore[arg-type]
    assert len(created) == 4


def test_login_sets_httponly_cookie_and_stores_hashed_refresh_token(
    auth_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    _register_sample_user(auth_client)
    resp = auth_client.post(
        "/api/auth/login",
        json={"email": "aria.traveler@example.com", "password": "StrongPass!23"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "refresh_token" not in body  # Never exposed in JSON response body
    set_cookie = resp.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "Path=/api/auth" in set_cookie
    assert "SameSite=lax" in set_cookie

    raw_cookie = resp.cookies.get("triptales_refresh_token")
    assert raw_cookie is not None
    assert len(fake_db.refresh_sessions.docs) == 1
    stored = next(iter(fake_db.refresh_sessions.docs.values()))
    assert stored["token_hash"] == hash_token(raw_cookie)
    assert stored["token_hash"] != raw_cookie
    assert stored["revoked"] is False


def test_refresh_rotates_token_and_rejects_reuse_revoking_family(
    auth_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    _register_sample_user(auth_client)
    _login_body, first_refresh = _login_and_get_cookie(auth_client)

    # First refresh rotates the cookie and returns a new access token.
    r1 = auth_client.post("/api/auth/refresh", cookies={"triptales_refresh_token": first_refresh})
    assert r1.status_code == 200
    r1_body = r1.json()
    second_refresh = r1.cookies.get("triptales_refresh_token")
    assert second_refresh is not None
    assert second_refresh != first_refresh

    # New access token works on protected endpoint.
    me_resp = auth_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {r1_body['access_token']}"},
    )
    assert me_resp.status_code == 200

    # Reusing the rotated first refresh token must fail AND revoke the entire family.
    reuse_resp = auth_client.post(
        "/api/auth/refresh", cookies={"triptales_refresh_token": first_refresh}
    )
    assert reuse_resp.status_code == 401
    assert all(doc["revoked"] is True for doc in fake_db.refresh_sessions.docs.values())

    # Second refresh token is now revoked as well.
    after_reuse = auth_client.post(
        "/api/auth/refresh", cookies={"triptales_refresh_token": second_refresh}
    )
    assert after_reuse.status_code == 401


def test_refresh_rejects_invalid_expired_and_access_token_types(
    auth_client: TestClient,
    auth_settings: Settings,
) -> None:
    _register_sample_user(auth_client)
    login_body, _cookie = _login_and_get_cookie(auth_client)

    # Invalid/garbage token
    bad = auth_client.post("/api/auth/refresh", cookies={"triptales_refresh_token": "not-a-jwt"})
    assert bad.status_code == 401

    # Access token presented as refresh token
    wrong_type = auth_client.post(
        "/api/auth/refresh", cookies={"triptales_refresh_token": login_body["access_token"]}
    )
    assert wrong_type.status_code == 401

    # Expired refresh token
    expired_refresh = jwt.encode(
        {
            "sub": login_body["user"]["id"],
            "email": login_body["user"]["email"],
            "type": "refresh",
            "jti": "expired-jti",
            "fam": "expired-fam",
            "iat": int((datetime.now(timezone.utc) - timedelta(days=10)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp()),
        },
        auth_settings.jwt_secret_key or TEST_JWT_SECRET,
        algorithm=auth_settings.jwt_algorithm,
    )
    exp_resp = auth_client.post(
        "/api/auth/refresh", cookies={"triptales_refresh_token": expired_refresh}
    )
    assert exp_resp.status_code == 401


def test_logout_revokes_session_and_blocks_subsequent_refresh(
    auth_client: TestClient,
) -> None:
    _register_sample_user(auth_client)
    _login_body, refresh_cookie = _login_and_get_cookie(auth_client)

    logout_resp = auth_client.post(
        "/api/auth/logout", cookies={"triptales_refresh_token": refresh_cookie}
    )
    assert logout_resp.status_code == 200

    refresh_after_logout = auth_client.post(
        "/api/auth/refresh", cookies={"triptales_refresh_token": refresh_cookie}
    )
    assert refresh_after_logout.status_code == 401


def test_refresh_and_logout_reject_disallowed_cross_origin(
    auth_client: TestClient,
) -> None:
    _register_sample_user(auth_client)
    _login_body, refresh_cookie = _login_and_get_cookie(auth_client)

    bad_refresh = auth_client.post(
        "/api/auth/refresh",
        headers={"Origin": "https://evil.example.com"},
        cookies={"triptales_refresh_token": refresh_cookie},
    )
    assert bad_refresh.status_code == 403

    bad_logout = auth_client.post(
        "/api/auth/logout",
        headers={"Origin": "https://evil.example.com"},
        cookies={"triptales_refresh_token": refresh_cookie},
    )
    assert bad_logout.status_code == 403


def test_production_sets_secure_cookie_flag(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
) -> None:
    prod_settings = _auth_settings(app_env="production")
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: prod_settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: prod_settings)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: prod_settings
    app.dependency_overrides[get_database] = lambda: fake_db
    try:
        with TestClient(app) as client:
            _register_sample_user(client)
            resp = client.post(
                "/api/auth/login",
                json={"email": "aria.traveler@example.com", "password": "StrongPass!23"},
            )
            assert resp.status_code == 200
            set_cookie = resp.headers.get("set-cookie", "")
            assert "Secure" in set_cookie
            assert "HttpOnly" in set_cookie
    finally:
        app.dependency_overrides.clear()
        mongodb_manager.close()
        get_settings.cache_clear()


def test_login_metrics_increment_without_exposing_pii(
    auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Successful and failed logins increment Prometheus counters without PII labels."""
    from prometheus_client import REGISTRY

    from app.utils.metrics import LOGIN_ATTEMPTS_TOTAL

    def _sample(name: str, labels: dict[str, str] | None = None) -> float:
        val = REGISTRY.get_sample_value(name, labels or {})
        return float(val) if val is not None else 0.0

    email = "aria.traveler@example.com"
    secret_pw = "StrongPass!23"

    before_attempts_ok = _sample("triptales_login_attempts_total", {"status": "success"})
    before_attempts_fail = _sample("triptales_login_attempts_total", {"status": "failure"})
    before_success = _sample("triptales_successful_logins_total")
    before_failed = _sample("triptales_failed_logins_total")

    _register_sample_user(auth_client)

    # Failed login (wrong password)
    bad = auth_client.post(
        "/api/auth/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    assert bad.status_code == 401

    assert _sample("triptales_login_attempts_total", {"status": "failure"}) == before_attempts_fail + 1.0
    assert _sample("triptales_failed_logins_total") == before_failed + 1.0
    assert _sample("triptales_successful_logins_total") == before_success

    # Successful login
    ok = auth_client.post(
        "/api/auth/login",
        json={"email": email, "password": secret_pw},
    )
    assert ok.status_code == 200
    assert "access_token" in ok.json()

    assert _sample("triptales_login_attempts_total", {"status": "success"}) == before_attempts_ok + 1.0
    assert _sample("triptales_successful_logins_total") == before_success + 1.0

    # Verify /metrics output contains no email or password
    metrics_text = auth_client.get("/metrics").text
    assert "triptales_login_attempts_total" in metrics_text
    assert "triptales_successful_logins_total" in metrics_text
    assert "triptales_failed_logins_total" in metrics_text
    assert email not in metrics_text
    assert secret_pw not in metrics_text

    # Metric recording failure must never break login
    def _boom(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("prometheus failure")

    monkeypatch.setattr(LOGIN_ATTEMPTS_TOTAL, "labels", _boom)
    ok_resilient = auth_client.post(
        "/api/auth/login",
        json={"email": email, "password": secret_pw},
    )
    assert ok_resilient.status_code == 200
