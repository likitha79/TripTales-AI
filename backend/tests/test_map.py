"""Unit and integration tests for Module 6: Interactive Travel Map & Location Management."""

from collections.abc import Generator
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from PIL import ExifTags, Image
from PIL.TiffImagePlugin import IFDRational
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.image_analysis import IMAGE_ANALYSES_COLLECTION, AnalysisStatus
from app.models.location import (
    MEMORY_LOCATIONS_COLLECTION,
    LocationSource,
    VerificationStatus,
)
from app.models.memory import MEMORIES_COLLECTION
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.travel_map.location_repository import (
    MEMORY_LOCATIONS_MEMORY_UNIQUE_INDEX_NAME,
    MEMORY_LOCATIONS_TRIP_USER_INDEX_NAME,
    ensure_location_indexes,
)
from main import create_app

TEST_JWT_SECRET = "unit-test-map-jwt-secret-key-do-not-use-in-prod"


class FakeInsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, keys: list[tuple[str, int]]) -> "FakeCursor":
        for field, direction in reversed(keys):
            self._docs.sort(key=lambda d: d[field], reverse=(direction == DESCENDING))
        return self

    def __iter__(self) -> Generator[dict[str, Any], None, None]:
        for doc in self._docs:
            yield dict(doc)


class FakeCollection:
    def __init__(self, unique_email: bool = False) -> None:
        self.docs: dict[ObjectId, dict[str, Any]] = {}
        self.indexes: list[tuple[list[tuple[str, int]], dict[str, Any]]] = []
        self._unique_email = unique_email

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        self.indexes.append((keys, kwargs))
        return kwargs.get("name", "index")

    def insert_one(self, document: dict[str, Any]) -> FakeInsertOneResult:
        if self._unique_email and any(
            doc["email"] == document["email"] for doc in self.docs.values()
        ):
            raise DuplicateKeyError("duplicate email")
        oid = ObjectId()
        stored = dict(document)
        stored["_id"] = oid
        self.docs[oid] = stored
        return FakeInsertOneResult(oid)

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def find(self, query: dict[str, Any]) -> FakeCursor:
        matches = [
            dict(doc)
            for doc in self.docs.values()
            if all(doc.get(k) == v for k, v in query.items())
        ]
        return FakeCursor(matches)

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        upsert: bool = False,
        return_document: ReturnDocument = ReturnDocument.AFTER,
    ) -> dict[str, Any] | None:
        target_oid: ObjectId | None = None
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                target_oid = oid
                break

        if target_oid is None:
            if not upsert:
                return None
            target_oid = ObjectId()
            new_doc: dict[str, Any] = {"_id": target_oid}
            new_doc.update(query)
            new_doc.update(update.get("$setOnInsert", {}))
            new_doc.update(update.get("$set", {}))
            self.docs[target_oid] = new_doc
            return dict(new_doc)

        before = dict(self.docs[target_oid])
        updated = dict(before)
        updated.update(update.get("$set", {}))
        self.docs[target_oid] = updated
        return dict(updated if return_document == ReturnDocument.AFTER else before)

    def delete_one(self, query: dict[str, Any]) -> Any:
        for oid, doc in list(self.docs.items()):
            if all(doc.get(k) == v for k, v in query.items()):
                del self.docs[oid]
                return MagicMock(deleted_count=1)
        return MagicMock(deleted_count=0)


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {
            USERS_COLLECTION: FakeCollection(unique_email=True),
            TRIPS_COLLECTION: FakeCollection(),
            MEMORIES_COLLECTION: FakeCollection(),
            IMAGE_ANALYSES_COLLECTION: FakeCollection(),
            MEMORY_LOCATIONS_COLLECTION: FakeCollection(),
            "refresh_sessions": FakeCollection(),
            "social_posts": FakeCollection(),
        }

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections[name]


def _make_settings(upload_dir: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "mongodb_uri": None,
        "jwt_secret_key": TEST_JWT_SECRET,
        "jwt_algorithm": "HS256",
        "jwt_access_token_expire_minutes": 60,
        "upload_dir": str(upload_dir),
        "map_location_threshold_km": 1.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_jpeg_bytes(
    color: tuple[int, int, int] = (70, 130, 180),
    exif_dt: str | None = "2026:12:10 10:00:00",
    gps: tuple[float, float] | None = None,
) -> bytes:
    image = Image.new("RGB", (40, 30), color=color)
    buf = BytesIO()
    if exif_dt is not None or gps is not None:
        exif = Image.Exif()
        if exif_dt is not None:
            exif[0x0132] = exif_dt
            exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
            exif_ifd[0x9003] = exif_dt
        if gps is not None:
            lat, lon = gps
            gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
            gps_ifd[1] = "N" if lat >= 0 else "S"
            lat_abs = abs(lat)
            lat_d = int(lat_abs)
            lat_m = int((lat_abs - lat_d) * 60)
            lat_s = round(((lat_abs - lat_d) * 60 - lat_m) * 60 * 100)
            gps_ifd[2] = (IFDRational(lat_d, 1), IFDRational(lat_m, 1), IFDRational(lat_s, 100))
            gps_ifd[3] = "E" if lon >= 0 else "W"
            lon_abs = abs(lon)
            lon_d = int(lon_abs)
            lon_m = int((lon_abs - lon_d) * 60)
            lon_s = round(((lon_abs - lon_d) * 60 - lon_m) * 60 * 100)
            gps_ifd[4] = (IFDRational(lon_d, 1), IFDRational(lon_m, 1), IFDRational(lon_s, 100))
        image.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        image.save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def upload_root(tmp_path: Path) -> Path:
    root = tmp_path / "uploads"
    root.mkdir()
    return root


@pytest.fixture
def map_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> Generator[TestClient, None, None]:
    settings = _make_settings(upload_root)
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


def _register_and_create_trip(
    client: TestClient,
    name: str = "Alice",
    email: str = "alice@example.com",
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    reg = client.post(
        "/api/auth/register",
        json={"full_name": name, "email": email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    trip_resp = client.post(
        "/api/trips",
        json={
            "title": "Japan Map Trip",
            "destination": "Kyoto",
            "start_date": "2026-12-10",
            "end_date": "2026-12-12",
            "description": "Temples and coast",
        },
        headers=headers,
    )
    assert trip_resp.status_code == 201
    return reg.json(), headers, trip_resp.json()


def _insert_analysis(
    fake_db: FakeDatabase,
    memory_id: str,
    trip_id: str,
    user_id: str,
    result: dict[str, Any],
) -> None:
    now = datetime.now(timezone.utc)
    fake_db[IMAGE_ANALYSES_COLLECTION].insert_one(
        {
            "memory_id": ObjectId(memory_id),
            "trip_id": ObjectId(trip_id),
            "user_id": ObjectId(user_id),
            "status": AnalysisStatus.COMPLETED.value,
            "model": "qwen/qwen3.8-27b",
            "attempt_count": 1,
            "result": result,
            "error_message": None,
            "analyzed_at": now,
            "created_at": now,
            "updated_at": now,
        }
    )


def test_ensure_location_indexes_creates_expected_indexes(fake_db: FakeDatabase) -> None:
    """ensure_location_indexes must create unique memory_id and (trip_id, user_id) indexes."""
    names = ensure_location_indexes(fake_db)  # type: ignore[arg-type]
    assert names == [
        MEMORY_LOCATIONS_MEMORY_UNIQUE_INDEX_NAME,
        MEMORY_LOCATIONS_TRIP_USER_INDEX_NAME,
    ]
    recorded = fake_db[MEMORY_LOCATIONS_COLLECTION].indexes
    assert recorded[0][0] == [("memory_id", ASCENDING)]
    assert recorded[0][1]["unique"] is True
    assert recorded[1][0] == [("trip_id", ASCENDING), ("user_id", ASCENDING)]


def test_exif_gps_missing_invalid_and_ai_suggestion_map_payload(
    map_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """Distinguishes valid EXIF GPS, missing GPS, invalid GPS, and unverified AI suggestions."""
    user, headers, trip = _register_and_create_trip(map_client)

    gps_photo_1 = _create_jpeg_bytes(color=(10, 20, 30), gps=(35.0116, 135.7681), exif_dt="2026:12:10 09:00:00")
    gps_photo_2 = _create_jpeg_bytes(color=(40, 50, 60), gps=(35.0122, 135.7688), exif_dt="2026:12:10 10:00:00")
    no_gps_ai = _create_jpeg_bytes(color=(70, 80, 90), exif_dt="2026:12:11 11:00:00")
    invalid_gps = _create_jpeg_bytes(color=(100, 110, 120), exif_dt="2026:12:11 12:00:00")

    up = map_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("kyoto1.jpg", gps_photo_1, "image/jpeg")),
            ("files", ("kyoto2.jpg", gps_photo_2, "image/jpeg")),
            ("files", ("ai_only.jpg", no_gps_ai, "image/jpeg")),
            ("files", ("bad_gps.jpg", invalid_gps, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    photos = up.json()

    # Inject out-of-range GPS into photos[3] to test invalid GPS handling
    fake_db[MEMORIES_COLLECTION].docs[ObjectId(photos[3]["id"])]["metadata"]["gps"] = {
        "latitude": 120.0,
        "longitude": 200.0,
        "altitude": None,
    }

    _insert_analysis(
        fake_db,
        photos[2]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "A quiet street with traditional wooden shops.",
            "caption": "Traditional wooden street.",
            "objects_detected": ["lantern"],
            "buildings_and_landmarks": ["Machiyas"],
            "natural_elements": [],
            "activities": ["sightseeing"],
            "possible_location": "Gion District",
            "confidence": "medium",
        },
    )

    map_resp = map_client.get(f"/api/trips/{trip['id']}/map", headers=headers)
    assert map_resp.status_code == 200
    data = map_resp.json()

    assert data["total_markers"] == 2
    assert data["total_unlocated"] == 2
    assert data["center"] is not None
    assert len(data["nearby_groups"]) == 1
    assert data["nearby_groups"][0]["memory_count"] == 2

    for marker in data["markers"]:
        assert marker["location_source"] == LocationSource.EXIF_GPS.value
        assert marker["verification_status"] == VerificationStatus.VERIFIED.value
        assert marker["thumbnail_url"] == f"/api/trips/{trip['id']}/memories/{marker['memory_id']}/media"
        assert str(upload_root) not in str(marker)

    unlocated_by_id = {u["memory_id"]: u for u in data["unlocated_memories"]}
    assert unlocated_by_id[photos[2]["id"]]["location_source"] == LocationSource.AI_SUGGESTION.value
    assert unlocated_by_id[photos[2]["id"]]["verification_status"] == VerificationStatus.UNVERIFIED.value
    assert unlocated_by_id[photos[2]["id"]]["location_name"] == "Gion District"
    assert unlocated_by_id[photos[3]["id"]]["gps_status"] == "invalid"

    # Safe authenticated media endpoint serves image bytes
    media_resp = map_client.get(data["markers"][0]["thumbnail_url"], headers=headers)
    assert media_resp.status_code == 200
    assert media_resp.headers["content-type"] == "image/jpeg"


def test_manual_location_validation_gps_protection_update_and_delete(
    map_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Validates coordinates, protects EXIF GPS unless explicit, and deletes only manual overrides."""
    _, headers, trip = _register_and_create_trip(map_client)
    gps_photo = _create_jpeg_bytes(gps=(35.0116, 135.7681))
    no_gps_photo = _create_jpeg_bytes()

    up = map_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("with_gps.jpg", gps_photo, "image/jpeg")),
            ("files", ("no_gps.jpg", no_gps_photo, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    gps_mem, no_gps_mem = up.json()

    # Invalid boundary coordinates -> 422
    assert (
        map_client.post(
            f"/api/trips/{trip['id']}/memories/{no_gps_mem['id']}/location",
            json={"latitude": 90.001, "longitude": 10.0},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        map_client.post(
            f"/api/trips/{trip['id']}/memories/{no_gps_mem['id']}/location",
            json={"latitude": 10.0, "longitude": -180.001},
            headers=headers,
        ).status_code
        == 422
    )

    # Valid boundary coordinates -> 200
    created = map_client.post(
        f"/api/trips/{trip['id']}/memories/{no_gps_mem['id']}/location",
        json={"latitude": -90.0, "longitude": 180.0, "location_name": "South Pole Edge", "confirm": True},
        headers=headers,
    )
    assert created.status_code == 200
    assert created.json()["location_source"] == LocationSource.MANUAL.value
    assert created.json()["verification_status"] == VerificationStatus.USER_CONFIRMED.value

    # Update via PUT (idempotent, single record in memory_locations)
    updated = map_client.put(
        f"/api/trips/{trip['id']}/memories/{no_gps_mem['id']}/location",
        json={"latitude": 35.0, "longitude": 135.7, "location_name": "Kyoto Station", "confirm": False},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["verification_status"] == VerificationStatus.UNVERIFIED.value
    assert len(fake_db[MEMORY_LOCATIONS_COLLECTION].docs) == 1

    # Attempting to overwrite verified EXIF GPS without replace_verified_gps=true -> 409
    blocked = map_client.post(
        f"/api/trips/{trip['id']}/memories/{gps_mem['id']}/location",
        json={"latitude": 35.5, "longitude": 135.5, "location_name": "Override"},
        headers=headers,
    )
    assert blocked.status_code == 409

    # Explicit replace_verified_gps=true succeeds while preserving original EXIF metadata
    replaced = map_client.put(
        f"/api/trips/{trip['id']}/memories/{gps_mem['id']}/location",
        json={
            "latitude": 35.5,
            "longitude": 135.5,
            "location_name": "Explicit Override",
            "replace_verified_gps": True,
        },
        headers=headers,
    )
    assert replaced.status_code == 200
    assert replaced.json()["location_source"] == LocationSource.MANUAL.value
    assert fake_db[MEMORIES_COLLECTION].docs[ObjectId(gps_mem["id"])]["metadata"]["gps"] is not None

    # Delete manual override -> 204, EXIF GPS remains intact
    deleted = map_client.delete(
        f"/api/trips/{trip['id']}/memories/{gps_mem['id']}/location",
        headers=headers,
    )
    assert deleted.status_code == 204
    assert fake_db[MEMORIES_COLLECTION].docs[ObjectId(gps_mem["id"])]["metadata"]["gps"] is not None

    # Deleting again -> 404
    assert (
        map_client.delete(
            f"/api/trips/{trip['id']}/memories/{gps_mem['id']}/location",
            headers=headers,
        ).status_code
        == 404
    )


def test_map_filters_ownership_auth_and_error_cases(
    map_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Supports map filters and enforces auth (401), ownership (403), and DB errors (503)."""
    user, alice_headers, trip = _register_and_create_trip(map_client, "Alice", "alice@example.com")
    _, bob_headers, _ = _register_and_create_trip(map_client, "Bob", "bob@example.com")

    p1 = _create_jpeg_bytes(gps=(35.0116, 135.7681), exif_dt="2026:12:10 09:00:00")
    p2 = _create_jpeg_bytes(gps=(35.6762, 139.6503), exif_dt="2026:12:12 12:00:00")
    up = map_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("d1.jpg", p1, "image/jpeg")), ("files", ("d3.jpg", p2, "image/jpeg"))],
        headers=alice_headers,
    )
    assert up.status_code == 201
    m1, m2 = up.json()

    _insert_analysis(
        fake_db,
        m1["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "Sandy beach coastline.",
            "caption": "Beach walk.",
            "objects_detected": [],
            "buildings_and_landmarks": [],
            "natural_elements": ["beach", "ocean"],
            "activities": ["swimming"],
            "confidence": "high",
        },
    )

    # Filter by date and activity
    filtered = map_client.get(
        f"/api/trips/{trip['id']}/map?start_date=2026-12-10&end_date=2026-12-10&activity=Beaches",
        headers=alice_headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total_markers"] == 1
    assert filtered.json()["markers"][0]["memory_id"] == m1["id"]

    # Locations list
    locs = map_client.get(f"/api/trips/{trip['id']}/locations", headers=alice_headers)
    assert locs.status_code == 200
    assert len(locs.json()) == 2

    # Auth -> 401
    assert map_client.get(f"/api/trips/{trip['id']}/map").status_code == 401
    assert map_client.get(f"/api/trips/{trip['id']}/locations").status_code == 401

    # Ownership -> 403
    assert map_client.get(f"/api/trips/{trip['id']}/map", headers=bob_headers).status_code == 403
    assert map_client.get(f"/api/trips/{trip['id']}/locations", headers=bob_headers).status_code == 403
    assert (
        map_client.get(
            f"/api/trips/{trip['id']}/memories/{m1['id']}/media", headers=bob_headers
        ).status_code
        == 403
    )

    # DB unavailable -> 503
    map_client.app.dependency_overrides[get_database] = lambda: None  # type: ignore[attr-defined]
    assert map_client.get(f"/api/trips/{trip['id']}/map", headers=alice_headers).status_code == 503


def test_lifespan_ensures_location_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """FastAPI lifespan should ensure memory_locations indexes when MongoDB is connected."""
    settings = _make_settings(upload_root)
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("main.mongodb_manager.connect", lambda _s: True)
    monkeypatch.setattr("main.mongodb_manager.get_database", lambda: fake_db)
    monkeypatch.setattr("main.mongodb_manager.close", lambda: None)
    monkeypatch.setattr("main.ensure_organization_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_highlight_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_story_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_journal_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_embedding_indexes", lambda _db: None)

    app = create_app()
    with TestClient(app):
        pass

    index_names = [
        kwargs["name"] for _, kwargs in fake_db[MEMORY_LOCATIONS_COLLECTION].indexes
    ]
    assert MEMORY_LOCATIONS_MEMORY_UNIQUE_INDEX_NAME in index_names
    assert MEMORY_LOCATIONS_TRIP_USER_INDEX_NAME in index_names
