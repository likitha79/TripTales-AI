"""Unit and integration tests for the Travel Management module (mocked MongoDB)."""

from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.trips.trip_repository import (
    TRIPS_USER_START_DATE_INDEX_NAME,
    ensure_trip_indexes,
)
from main import create_app

TEST_JWT_SECRET = "unit-test-trips-jwt-secret-key-do-not-use-in-prod"


class FakeInsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class FakeDeleteResult:
    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, keys: list[tuple[str, int]]) -> "FakeCursor":
        for field, direction in reversed(keys):
            self._docs.sort(
                key=lambda d: d[field],
                reverse=(direction == DESCENDING),
            )
        return self

    def __iter__(self) -> Generator[dict[str, Any], None, None]:
        for doc in self._docs:
            yield dict(doc)


class FakeUsersCollection:
    def __init__(self) -> None:
        self.docs: dict[ObjectId, dict[str, Any]] = {}
        self.unique_email_index = False

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        if keys == [("email", ASCENDING)] and kwargs.get("unique") is True:
            self.unique_email_index = True
        return kwargs.get("name", "index")

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def insert_one(self, document: dict[str, Any]) -> FakeInsertOneResult:
        if any(doc["email"] == document["email"] for doc in self.docs.values()):
            raise DuplicateKeyError("duplicate email")
        oid = ObjectId()
        stored = dict(document)
        stored["_id"] = oid
        self.docs[oid] = stored
        return FakeInsertOneResult(oid)


class FakeTripsCollection:
    def __init__(self) -> None:
        self.docs: dict[ObjectId, dict[str, Any]] = {}
        self.compound_index_created = False

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        if keys == [("user_id", ASCENDING), ("start_date", DESCENDING)]:
            self.compound_index_created = True
        return kwargs.get("name", "index")

    def insert_one(self, document: dict[str, Any]) -> FakeInsertOneResult:
        oid = ObjectId()
        stored = dict(document)
        stored["_id"] = oid
        self.docs[oid] = stored
        return FakeInsertOneResult(oid)

    def find(self, query: dict[str, Any]) -> FakeCursor:
        matches = [
            dict(doc)
            for doc in self.docs.values()
            if all(doc.get(k) == v for k, v in query.items())
        ]
        return FakeCursor(matches)

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        return_document: ReturnDocument = ReturnDocument.AFTER,
    ) -> dict[str, Any] | None:
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                before = dict(doc)
                if "$set" in update:
                    doc.update(update["$set"])
                self.docs[oid] = doc
                return dict(doc) if return_document == ReturnDocument.AFTER else before
        return None

    def delete_one(self, query: dict[str, Any]) -> FakeDeleteResult:
        for oid, doc in list(self.docs.items()):
            if all(doc.get(k) == v for k, v in query.items()):
                del self.docs[oid]
                return FakeDeleteResult(1)
        return FakeDeleteResult(0)


class FakeDatabase:
    def __init__(self) -> None:
        self.users = FakeUsersCollection()
        self.trips = FakeTripsCollection()
        self.refresh_sessions = FakeTripsCollection()

    def __getitem__(self, name: str) -> Any:
        if name == USERS_COLLECTION:
            return self.users
        if name == TRIPS_COLLECTION:
            return self.trips
        if name == "refresh_sessions":
            return self.refresh_sessions
        if name == "social_posts":
            return self.refresh_sessions
        raise KeyError(f"Unexpected collection: {name}")


def _trip_settings() -> Settings:
    return Settings(
        _env_file=None,
        mongodb_uri=None,
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=60,
    )


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def trips_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
) -> Generator[TestClient, None, None]:
    settings = _trip_settings()
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_database] = lambda: fake_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        mongodb_manager.close()
        get_settings.cache_clear()


def _register_and_login(
    client: TestClient,
    full_name: str,
    email: str,
    password: str = "StrongPass!123",
) -> tuple[dict[str, Any], dict[str, str]]:
    reg = client.post(
        "/api/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    return reg.json(), {"Authorization": f"Bearer {token}"}


def _create_trip(
    client: TestClient,
    headers: dict[str, str],
    **overrides: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": "Kyoto Autumn Adventure",
        "destination": "Kyoto, Japan",
        "start_date": "2026-10-10",
        "end_date": "2026-10-18",
        "description": "Temples, street food, and bamboo groves.",
    }
    payload.update(overrides)
    response = client.post("/api/trips", json=payload, headers=headers)
    assert response.status_code == 201
    return response.json()


def test_ensure_trip_indexes_creates_compound_index(fake_db: FakeDatabase) -> None:
    """ensure_trip_indexes should create (user_id ASC, start_date DESC) index."""
    index_name = ensure_trip_indexes(fake_db)  # type: ignore[arg-type]

    assert index_name == TRIPS_USER_START_DATE_INDEX_NAME
    assert fake_db.trips.compound_index_created is True


def test_create_trip_success_and_objectid_storage(
    trips_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Creating a trip should associate it with the user's ObjectId and UTC timestamps."""
    user, headers = _register_and_login(trips_client, "Alice", "alice@example.com")

    trip = _create_trip(
        trips_client,
        headers,
        title="  Kyoto Autumn Adventure  ",
        destination="  Kyoto, Japan  ",
        description="  Temples and tea.  ",
    )

    assert trip["user_id"] == user["id"]
    assert trip["title"] == "Kyoto Autumn Adventure"
    assert trip["destination"] == "Kyoto, Japan"
    assert trip["start_date"] == "2026-10-10"
    assert trip["end_date"] == "2026-10-18"
    assert trip["description"] == "Temples and tea."
    assert ObjectId.is_valid(trip["id"])
    assert "created_at" in trip and "updated_at" in trip
    assert "_id" not in trip

    stored = fake_db.trips.find_one({"_id": ObjectId(trip["id"])})
    assert stored is not None
    assert isinstance(stored["user_id"], ObjectId)
    assert str(stored["user_id"]) == user["id"]
    assert stored["created_at"].tzinfo == timezone.utc
    assert stored["updated_at"].tzinfo == timezone.utc


def test_create_trip_allows_same_day_trip_and_default_description(
    trips_client: TestClient,
) -> None:
    """Same-day trips (start_date == end_date) and omitted description should succeed."""
    _, headers = _register_and_login(trips_client, "Alice", "alice@example.com")

    response = trips_client.post(
        "/api/trips",
        json={
            "title": "Day Hike",
            "destination": "Lake Tahoe",
            "start_date": "2026-07-04",
            "end_date": "2026-07-04",
        },
        headers=headers,
    )

    assert response.status_code == 201
    assert response.json()["description"] == ""


@pytest.mark.parametrize(
    "payload",
    [
        {
            "title": "   ",
            "destination": "Paris",
            "start_date": "2026-05-01",
            "end_date": "2026-05-05",
        },
        {
            "title": "Paris",
            "destination": "   ",
            "start_date": "2026-05-01",
            "end_date": "2026-05-05",
        },
        {
            "title": "Backwards Trip",
            "destination": "Rome",
            "start_date": "2026-05-10",
            "end_date": "2026-05-05",
        },
        {
            "destination": "Lisbon",
            "start_date": "2026-05-01",
            "end_date": "2026-05-05",
        },
    ],
)
def test_create_trip_validation_errors(
    trips_client: TestClient,
    payload: dict[str, Any],
) -> None:
    """Invalid trip creation payloads should fail with HTTP 422."""
    _, headers = _register_and_login(trips_client, "Alice", "alice@example.com")

    response = trips_client.post("/api/trips", json=payload, headers=headers)

    assert response.status_code == 422
    assert response.json()["detail"] == "Validation error"


def test_list_trips_filters_by_user_and_sorts_newest_first(
    trips_client: TestClient,
) -> None:
    """GET /api/trips should return only the caller's trips sorted by start_date DESC."""
    _, alice_headers = _register_and_login(trips_client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_login(trips_client, "Bob", "bob@example.com")

    _create_trip(
        trips_client, alice_headers, title="Old Trip", start_date="2024-01-01", end_date="2024-01-05"
    )
    _create_trip(
        trips_client, alice_headers, title="Newest Trip", start_date="2026-12-01", end_date="2026-12-10"
    )
    _create_trip(
        trips_client, alice_headers, title="Mid Trip", start_date="2025-06-15", end_date="2025-06-20"
    )
    _create_trip(
        trips_client, bob_headers, title="Bob Secret Trip", start_date="2027-01-01", end_date="2027-01-05"
    )

    response = trips_client.get("/api/trips", headers=alice_headers)

    assert response.status_code == 200
    titles = [trip["title"] for trip in response.json()]
    assert titles == ["Newest Trip", "Mid Trip", "Old Trip"]


def test_get_trip_by_id_and_ownership_checks(trips_client: TestClient) -> None:
    """GET /api/trips/{trip_id} should enforce ownership, 404, and 400 on invalid ID."""
    _, alice_headers = _register_and_login(trips_client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_login(trips_client, "Bob", "bob@example.com")

    created = _create_trip(trips_client, alice_headers)

    ok_resp = trips_client.get(f"/api/trips/{created['id']}", headers=alice_headers)
    assert ok_resp.status_code == 200
    assert ok_resp.json() == created

    forbidden = trips_client.get(f"/api/trips/{created['id']}", headers=bob_headers)
    assert forbidden.status_code == 403

    not_found = trips_client.get(f"/api/trips/{ObjectId()}", headers=alice_headers)
    assert not_found.status_code == 404

    bad_id = trips_client.get("/api/trips/not-an-object-id", headers=alice_headers)
    assert bad_id.status_code == 400


def test_update_trip_full_and_partial_and_date_validation(
    trips_client: TestClient,
) -> None:
    """PUT /api/trips/{trip_id} should validate merged dates, reject nulls/empty, and update updated_at."""
    _, alice_headers = _register_and_login(trips_client, "Alice", "alice@example.com")
    created = _create_trip(
        trips_client,
        alice_headers,
        start_date="2026-10-10",
        end_date="2026-10-18",
    )

    partial = trips_client.put(
        f"/api/trips/{created['id']}",
        json={"title": "  Kyoto Winter Escape  ", "end_date": "2026-10-20"},
        headers=alice_headers,
    )
    assert partial.status_code == 200
    updated = partial.json()
    assert updated["title"] == "Kyoto Winter Escape"
    assert updated["destination"] == created["destination"]
    assert updated["start_date"] == "2026-10-10"
    assert updated["end_date"] == "2026-10-20"
    assert updated["created_at"] == created["created_at"]
    assert datetime.fromisoformat(updated["updated_at"]) >= datetime.fromisoformat(
        created["updated_at"]
    )

    # Updating only end_date earlier than stored start_date -> 422
    bad_end = trips_client.put(
        f"/api/trips/{created['id']}",
        json={"end_date": "2026-10-01"},
        headers=alice_headers,
    )
    assert bad_end.status_code == 422

    # Updating only start_date later than stored end_date -> 422
    bad_start = trips_client.put(
        f"/api/trips/{created['id']}",
        json={"start_date": "2026-12-01"},
        headers=alice_headers,
    )
    assert bad_start.status_code == 422

    # Empty update body -> 400
    empty_update = trips_client.put(
        f"/api/trips/{created['id']}",
        json={},
        headers=alice_headers,
    )
    assert empty_update.status_code == 400

    # Explicit null value -> 422
    null_update = trips_client.put(
        f"/api/trips/{created['id']}",
        json={"title": None},
        headers=alice_headers,
    )
    assert null_update.status_code == 422


def test_update_trip_ownership_and_error_cases(trips_client: TestClient) -> None:
    """Users must not update another user's trip; invalid/missing IDs handled cleanly."""
    _, alice_headers = _register_and_login(trips_client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_login(trips_client, "Bob", "bob@example.com")
    created = _create_trip(trips_client, alice_headers, title="Original Title")

    forbidden = trips_client.put(
        f"/api/trips/{created['id']}",
        json={"title": "Hacked Title"},
        headers=bob_headers,
    )
    assert forbidden.status_code == 403

    verify = trips_client.get(f"/api/trips/{created['id']}", headers=alice_headers)
    assert verify.json()["title"] == "Original Title"

    assert (
        trips_client.put(
            f"/api/trips/{ObjectId()}",
            json={"title": "Missing"},
            headers=alice_headers,
        ).status_code
        == 404
    )
    assert (
        trips_client.put(
            "/api/trips/invalid-id",
            json={"title": "Invalid"},
            headers=alice_headers,
        ).status_code
        == 400
    )


def test_delete_trip_and_ownership_protection(trips_client: TestClient) -> None:
    """DELETE /api/trips/{trip_id} should remove owned trips and block other users."""
    _, alice_headers = _register_and_login(trips_client, "Alice", "alice@example.com")
    _, bob_headers = _register_and_login(trips_client, "Bob", "bob@example.com")
    created = _create_trip(trips_client, alice_headers)

    forbidden = trips_client.delete(f"/api/trips/{created['id']}", headers=bob_headers)
    assert forbidden.status_code == 403

    still_exists = trips_client.get(f"/api/trips/{created['id']}", headers=alice_headers)
    assert still_exists.status_code == 200

    deleted = trips_client.delete(f"/api/trips/{created['id']}", headers=alice_headers)
    assert deleted.status_code == 204
    assert deleted.content == b""

    after_delete = trips_client.get(f"/api/trips/{created['id']}", headers=alice_headers)
    assert after_delete.status_code == 404

    assert trips_client.delete(f"/api/trips/{ObjectId()}", headers=alice_headers).status_code == 404
    assert trips_client.delete("/api/trips/bad-id", headers=alice_headers).status_code == 400


def test_delete_trip_cascades_child_collections_and_upload_dir(tmp_path: Any) -> None:
    """TripService.delete_trip should remove child documents and the trip upload folder."""
    from app.core.config import Settings
    from app.services.trips.trip_service import TripService

    class ChildFakeCollection:
        def __init__(self) -> None:
            self.deleted_queries: list[dict[str, Any]] = []

        def delete_many(self, query: dict[str, Any]) -> None:
            self.deleted_queries.append(query)

    class CascadeFakeDB(FakeDatabase):
        def __init__(self) -> None:
            super().__init__()
            self.child_cols: dict[str, ChildFakeCollection] = {
                name: ChildFakeCollection()
                for name in (
                    "memories",
                    "image_analyses",
                    "trip_organizations",
                    "trip_highlights",
                    "memory_locations",
                    "travel_stories",
                    "travel_journals",
                )
            }

        def __getitem__(self, name: str) -> Any:
            if name in self.child_cols:
                return self.child_cols[name]
            return super().__getitem__(name)

    db = CascadeFakeDB()
    user_id = str(ObjectId())
    trip_oid = db.trips.insert_one(
        {
            "user_id": ObjectId(user_id),
            "title": "Cascade Trip",
            "destination": "Osaka",
            "start_date": "2026-10-01",
            "end_date": "2026-10-02",
            "description": None,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    ).inserted_id
    trip_id = str(trip_oid)

    upload_dir = tmp_path / "uploads"
    trip_upload_dir = upload_dir / user_id / trip_id
    trip_upload_dir.mkdir(parents=True)
    (trip_upload_dir / "photo.jpg").write_bytes(b"fake-jpg")

    settings = Settings(
        _env_file=None,
        jwt_secret_key=TEST_JWT_SECRET,
        upload_dir=str(upload_dir),
    )
    service = TripService(database=db, settings=settings)  # type: ignore[arg-type]
    service.delete_trip(trip_id, user_id)

    assert not trip_upload_dir.exists()
    for col in db.child_cols.values():
        assert col.deleted_queries == [{"trip_id": trip_oid, "user_id": ObjectId(user_id)}]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        (
            "POST",
            "/api/trips",
            {
                "title": "Trip",
                "destination": "Place",
                "start_date": "2026-01-01",
                "end_date": "2026-01-02",
            },
        ),
        ("GET", "/api/trips", None),
        ("GET", f"/api/trips/{ObjectId()}", None),
        ("PUT", f"/api/trips/{ObjectId()}", {"title": "Updated"}),
        ("DELETE", f"/api/trips/{ObjectId()}", None),
    ],
)
def test_all_trip_endpoints_require_authentication(
    trips_client: TestClient,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    """Every trip endpoint must reject unauthenticated and invalid-token requests with 401."""
    missing = trips_client.request(method, path, json=body)
    assert missing.status_code == 401
    assert missing.headers.get("www-authenticate") == "Bearer"

    invalid = trips_client.request(
        method,
        path,
        json=body,
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert invalid.status_code == 401


def test_lifespan_ensures_trip_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
) -> None:
    """FastAPI lifespan should ensure both user and trip indexes on startup."""
    settings = _trip_settings()
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)

    with (
        patch.object(mongodb_manager, "connect", MagicMock(return_value=True)),
        patch.object(mongodb_manager, "get_database", MagicMock(return_value=fake_db)),
        patch.object(mongodb_manager, "close"),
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
            assert fake_db.trips.compound_index_created is True

    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("start_date", "end_date", "description"),
    [
        ("2022-03-10", "2022-03-18", ""),
        ("2024-05-01", "2024-05-01", None),
        ("2026-12-17", "2026-12-24", ""),
        ("2026-12-17", "2026-12-24", None),
    ],
)
def test_create_trip_supports_past_and_valid_iso_date_ranges(
    trips_client: TestClient,
    start_date: str,
    end_date: str,
    description: str | None,
) -> None:
    """Past trips, same-day trips, and valid ISO ranges with empty/null descriptions succeed."""
    _, headers = _register_and_login(trips_client, "Alice", "alice@example.com")
    response = trips_client.post(
        "/api/trips",
        json={
            "title": "FamilyTrip",
            "destination": "Goa",
            "start_date": start_date,
            "end_date": end_date,
            "description": description,
        },
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["start_date"] == start_date
    assert body["end_date"] == end_date
    assert body["description"] == ""


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [
        ("2026-12-24", "2026-12-17"),
        ("17-12-2026", "24-12-2026"),
    ],
)
def test_create_trip_rejects_invalid_date_ranges_and_non_iso_formats(
    trips_client: TestClient,
    start_date: str,
    end_date: str,
) -> None:
    """End dates before start dates and non-ISO DD-MM-YYYY strings must return 422."""
    _, headers = _register_and_login(trips_client, "Alice", "alice@example.com")
    response = trips_client.post(
        "/api/trips",
        json={
            "title": "FamilyTrip",
            "destination": "Goa",
            "start_date": start_date,
            "end_date": end_date,
            "description": "",
        },
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Validation error"
