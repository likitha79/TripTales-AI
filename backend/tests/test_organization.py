"""Unit and integration tests for Module 4: Intelligent Travel Memory Organization."""

from collections.abc import Generator
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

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
from app.models.memory import MEMORIES_COLLECTION
from app.models.organization import TRIP_ORGANIZATIONS_COLLECTION
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.organization.organization_repository import (
    TRIP_ORGANIZATIONS_TRIP_UNIQUE_INDEX_NAME,
    TRIP_ORGANIZATIONS_USER_TRIP_INDEX_NAME,
    ensure_organization_indexes,
)
from main import create_app

TEST_JWT_SECRET = "unit-test-organization-jwt-secret-key-do-not-use-in-prod"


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
            TRIP_ORGANIZATIONS_COLLECTION: FakeCollection(),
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
        "organization_location_threshold_km": 1.0,
        "organization_min_album_size": 2,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_jpeg_bytes(
    color: tuple[int, int, int] = (70, 130, 180),
    exif_dt: str | None = None,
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
def org_client(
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
    start_date: str = "2026-12-10",
    end_date: str = "2026-12-12",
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
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    trip_resp = client.post(
        "/api/trips",
        json={
            "title": "Coastal Getaway",
            "destination": "Goa",
            "start_date": start_date,
            "end_date": end_date,
            "description": "Winter trip",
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


def test_ensure_organization_indexes_creates_expected_indexes(fake_db: FakeDatabase) -> None:
    """ensure_organization_indexes must create unique trip_id and compound user/trip indexes."""
    names = ensure_organization_indexes(fake_db)  # type: ignore[arg-type]
    assert names == [
        TRIP_ORGANIZATIONS_TRIP_UNIQUE_INDEX_NAME,
        TRIP_ORGANIZATIONS_USER_TRIP_INDEX_NAME,
    ]
    recorded = fake_db[TRIP_ORGANIZATIONS_COLLECTION].indexes
    assert recorded[0][0] == [("trip_id", ASCENDING)]
    assert recorded[0][1]["unique"] is True
    assert recorded[1][0] == [("user_id", ASCENDING), ("trip_id", ASCENDING)]


def test_chronological_exif_local_dates_and_missing_dates(
    org_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """EXIF local dates stay on their local travel day; missing/invalid dates fall back to created_at."""
    _, headers, trip = _register_and_create_trip(
        org_client, start_date="2026-12-10", end_date="2026-12-12"
    )
    # Late-night local EXIF timestamp (23:45:00) must remain on 2026-12-10 (Day 1), not shift to Dec 11.
    day1_photo = _create_jpeg_bytes(color=(255, 0, 0), exif_dt="2026:12:10 23:45:00")
    day2_photo = _create_jpeg_bytes(color=(0, 255, 0), exif_dt="2026:12:11 08:15:00")
    no_exif_photo = _create_jpeg_bytes(color=(0, 0, 255))

    up = org_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("night.jpg", day1_photo, "image/jpeg")),
            ("files", ("morning.jpg", day2_photo, "image/jpeg")),
            ("files", ("noexif.jpg", no_exif_photo, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    uploaded = up.json()

    # Corrupt metadata captured_at on the third photo and set created_at to 2026-12-12.
    third_oid = ObjectId(uploaded[2]["id"])
    fake_db[MEMORIES_COLLECTION].docs[third_oid]["metadata"]["captured_at"] = "invalid-date"
    fake_db[MEMORIES_COLLECTION].docs[third_oid]["created_at"] = datetime(
        2026, 12, 12, 10, 0, tzinfo=timezone.utc
    )

    org_resp = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert org_resp.status_code == 200
    timeline = org_resp.json()["timeline"]

    assert [d["date"] for d in timeline] == ["2026-12-10", "2026-12-11", "2026-12-12"]
    assert [d["day_number"] for d in timeline] == [1, 2, 3]
    assert timeline[0]["label"] == "Day 1 – December 10"
    assert timeline[0]["memories"][0]["timestamp_source"] == "exif"
    assert timeline[2]["memories"][0]["timestamp_source"] == "upload_created_at"


def test_date_only_trip_boundaries_handle_outside_dates(org_client: TestClient) -> None:
    """Memories outside [start_date, end_date] are grouped separately without failing."""
    _, headers, trip = _register_and_create_trip(
        org_client, start_date="2026-12-10", end_date="2026-12-10"
    )
    in_trip = _create_jpeg_bytes(color=(10, 20, 30), exif_dt="2026:12:10 12:00:00")
    before_trip = _create_jpeg_bytes(color=(40, 50, 60), exif_dt="2026:12:08 12:00:00")

    up = org_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("in.jpg", in_trip, "image/jpeg")),
            ("files", ("before.jpg", before_trip, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201

    resp = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert resp.status_code == 200
    timeline = resp.json()["timeline"]
    assert len(timeline) == 2
    assert timeline[0]["is_within_trip_dates"] is False
    assert timeline[0]["day_number"] is None
    assert timeline[1]["is_within_trip_dates"] is True
    assert timeline[1]["day_number"] == 1


def test_location_grouping_gps_clusters_uncertain_ai_and_unknown(
    org_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Nearby GPS photos cluster together, uncertain AI locations stay unknown, and GPS is preserved."""
    user, headers, trip = _register_and_create_trip(org_client)
    # Two nearby GPS photos (~150m apart) and one distant GPS photo (>5km apart)
    gps_a1 = _create_jpeg_bytes(color=(10, 10, 10), gps=(15.5490, 73.7550))
    gps_a2 = _create_jpeg_bytes(color=(20, 20, 20), gps=(15.5498, 73.7556))
    gps_b = _create_jpeg_bytes(color=(30, 30, 30), gps=(15.2993, 74.1240))
    no_gps_uncertain = _create_jpeg_bytes(color=(40, 40, 40))

    up = org_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("a1.jpg", gps_a1, "image/jpeg")),
            ("files", ("a2.jpg", gps_a2, "image/jpeg")),
            ("files", ("b.jpg", gps_b, "image/jpeg")),
            ("files", ("uncertain.jpg", no_gps_uncertain, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    items = up.json()

    # Add uncertain AI analysis for photo without GPS -> must NOT be claimed as a confirmed location
    _insert_analysis(
        fake_db,
        items[3]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "A sandy shoreline with waves.",
            "caption": "Sandy beach at sunset.",
            "objects_detected": ["sand", "waves"],
            "buildings_and_landmarks": [],
            "natural_elements": ["beach", "ocean"],
            "activities": ["walking"],
            "possible_location": "Calangute Beach",
            "location_evidence": None,
            "confidence": "low",
            "uncertainty_notes": "Location cannot be determined reliably from generic beach features.",
        },
    )

    resp = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert resp.status_code == 200
    loc_groups = resp.json()["location_groups"]

    gps_groups = [g for g in loc_groups if g["source"] == "gps_cluster"]
    unknown_groups = [g for g in loc_groups if g["source"] == "unknown"]
    assert len(gps_groups) == 2
    assert sorted(g["memory_count"] for g in gps_groups) == [1, 2]
    assert len(unknown_groups) == 1
    assert unknown_groups[0]["label"] == "Location unknown"
    assert unknown_groups[0]["memory_ids"] == [items[3]["id"]]

    # Verify original GPS metadata is preserved
    first_gps_mem = gps_groups[0]["memories"][0]
    assert first_gps_mem["gps"] is not None
    assert "latitude" in first_gps_mem["gps"]
    assert "longitude" in first_gps_mem["gps"]


def test_activity_categorization_and_automatic_albums(
    org_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """AI analysis, notes, and ambiguous items categorize properly and generate deduplicated albums."""
    user, headers, trip = _register_and_create_trip(
        org_client, start_date="2026-12-10", end_date="2026-12-11"
    )
    beach_1 = _create_jpeg_bytes(color=(100, 180, 220), exif_dt="2026:12:10 10:00:00")
    beach_2 = _create_jpeg_bytes(color=(110, 190, 230), exif_dt="2026:12:10 11:00:00")
    food_1 = _create_jpeg_bytes(color=(220, 120, 80), exif_dt="2026:12:11 13:00:00")
    unclear_1 = _create_jpeg_bytes(color=(50, 50, 50), exif_dt="2026:12:11 15:00:00")

    up = org_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("beach1.jpg", beach_1, "image/jpeg")),
            ("files", ("beach2.jpg", beach_2, "image/jpeg")),
            ("files", ("food1.jpg", food_1, "image/jpeg")),
            ("files", ("unclear1.jpg", unclear_1, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    photos = up.json()

    _insert_analysis(
        fake_db,
        photos[0]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "Sunny coastal beach with ocean waves.",
            "caption": "Morning at the beach.",
            "objects_detected": ["umbrella"],
            "buildings_and_landmarks": [],
            "natural_elements": ["beach", "ocean", "sand"],
            "activities": ["swimming"],
            "confidence": "high",
        },
    )
    _insert_analysis(
        fake_db,
        photos[1]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "Golden shoreline along the coast.",
            "caption": "Shoreline view.",
            "objects_detected": [],
            "buildings_and_landmarks": [],
            "natural_elements": ["shore", "sea"],
            "activities": ["surfing"],
            "confidence": "high",
        },
    )
    _insert_analysis(
        fake_db,
        photos[2]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "Seafood lunch served at a seaside restaurant.",
            "caption": "Local lunch dish.",
            "objects_detected": ["plate", "fork"],
            "buildings_and_landmarks": [],
            "natural_elements": [],
            "activities": ["dining"],
            "confidence": "high",
        },
    )
    # No analysis on photos[3] -> should fall back to Other

    # Add a food note so Food has 2 memories and qualifies for "Food and Dining" album
    note_resp = org_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Dinner spot", "content": "Amazing seafood dinner and dessert at the cafe."},
        headers=headers,
    )
    assert note_resp.status_code == 201

    resp = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert resp.status_code == 200
    data = resp.json()

    categories = {c["category"]: c["memory_ids"] for c in data["category_groups"]}
    assert set(categories["Beaches"]) == {photos[0]["id"], photos[1]["id"]}
    assert set(categories["Food"]) == {photos[2]["id"], note_resp.json()["id"]}
    assert photos[3]["id"] in categories["Other"]

    albums = {a["album_id"]: a for a in data["albums"]}
    assert "day-1" in albums
    assert "category-beaches" in albums
    assert albums["category-beaches"]["title"] == "Beach Memories"
    assert "category-food" in albums
    assert albums["category-food"]["title"] == "Food and Dining"

    # Album detail endpoint works and returns no duplicate memory IDs
    detail = org_client.get(
        f"/api/trips/{trip['id']}/albums/category-beaches", headers=headers
    )
    assert detail.status_code == 200
    assert len(detail.json()["memory_ids"]) == len(set(detail.json()["memory_ids"]))


def test_exact_duplicate_detection_preserves_files_and_reports_similarity_status(
    org_client: TestClient,
    upload_root: Path,
) -> None:
    """Identical SHA-256 files with different names are grouped without deleting files."""
    _, headers, trip = _register_and_create_trip(org_client)
    identical_bytes = _create_jpeg_bytes(color=(123, 45, 67))
    unique_bytes = _create_jpeg_bytes(color=(200, 200, 200))

    up = org_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("copy_one.jpg", identical_bytes, "image/jpeg")),
            ("files", ("renamed_copy.jpg", identical_bytes, "image/jpeg")),
            ("files", ("unique.jpg", unique_bytes, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    uploaded = up.json()

    org_resp = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert org_resp.status_code == 200

    dup_resp = org_client.get(f"/api/trips/{trip['id']}/duplicates", headers=headers)
    assert dup_resp.status_code == 200
    report = dup_resp.json()

    assert report["total_duplicate_files"] == 2
    assert len(report["exact_duplicate_groups"]) == 1
    group = report["exact_duplicate_groups"][0]
    assert set(group["memory_ids"]) == {uploaded[0]["id"], uploaded[1]["id"]}
    assert set(group["filenames"]) == {"copy_one.jpg", "renamed_copy.jpg"}
    assert report["visual_similarity"]["status"] == "not_configured"
    assert report["visual_similarity"]["similar_groups"] == []

    # Original files must remain untouched on disk
    for item in uploaded:
        assert (upload_root / item["storage_path"]).exists()


def test_idempotent_organization_and_reorganization_on_new_memory(
    org_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Re-organizing is idempotent and updates cleanly when new memories are uploaded."""
    _, headers, trip = _register_and_create_trip(org_client)
    up1 = org_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Day 1", "content": "Visited a museum and temple."},
        headers=headers,
    )
    assert up1.status_code == 201

    first = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    second = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert first.status_code == 200
    assert second.status_code == 200
    assert len(fake_db[TRIP_ORGANIZATIONS_COLLECTION].docs) == 1
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["albums"] == second.json()["albums"]

    # Upload a new memory and reorganize
    up2 = org_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Market", "content": "Souvenir shopping at the night market."},
        headers=headers,
    )
    assert up2.status_code == 201

    reorg = org_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert reorg.status_code == 200
    assert reorg.json()["memory_count"] == 2
    assert len(fake_db[TRIP_ORGANIZATIONS_COLLECTION].docs) == 1


def test_empty_trip_and_missing_organization_and_error_cases(
    org_client: TestClient,
) -> None:
    """Empty trips organize cleanly; invalid IDs, ownership, auth, and DB failures return proper codes."""
    _, alice_headers, trip = _register_and_create_trip(org_client, "Alice", "alice@example.com")
    _, bob_headers, _ = _register_and_create_trip(org_client, "Bob", "bob@example.com")

    # Unauthenticated -> 401
    assert org_client.post(f"/api/trips/{trip['id']}/organize").status_code == 401
    assert org_client.get(f"/api/trips/{trip['id']}/organization").status_code == 401

    # Not yet organized -> 404
    assert org_client.get(f"/api/trips/{trip['id']}/organization", headers=alice_headers).status_code == 404

    # Empty trip organization succeeds with 0 memories
    empty_org = org_client.post(f"/api/trips/{trip['id']}/organize", headers=alice_headers)
    assert empty_org.status_code == 200
    assert empty_org.json()["memory_count"] == 0
    assert empty_org.json()["timeline"] == []
    assert empty_org.json()["albums"] == []

    # Retrieval endpoints return 200; unknown album returns 404
    assert org_client.get(f"/api/trips/{trip['id']}/organization", headers=alice_headers).status_code == 200
    assert org_client.get(f"/api/trips/{trip['id']}/timeline", headers=alice_headers).status_code == 200
    assert org_client.get(f"/api/trips/{trip['id']}/albums", headers=alice_headers).status_code == 200
    assert org_client.get(f"/api/trips/{trip['id']}/albums/missing", headers=alice_headers).status_code == 404

    # Ownership enforcement -> 403
    for method, suffix in [
        ("post", "/organize"),
        ("get", "/organization"),
        ("get", "/timeline"),
        ("get", "/albums"),
        ("get", "/albums/day-1"),
        ("get", "/duplicates"),
    ]:
        resp = getattr(org_client, method)(
            f"/api/trips/{trip['id']}{suffix}", headers=bob_headers
        )
        assert resp.status_code == 403

    # Invalid ObjectId -> 400; nonexistent ObjectId -> 404
    assert org_client.post("/api/trips/not-an-id/organize", headers=alice_headers).status_code == 400
    assert (
        org_client.post(f"/api/trips/{ObjectId()}/organize", headers=alice_headers).status_code
        == 404
    )

    # Database unavailable -> 503
    org_client.app.dependency_overrides[get_database] = lambda: None  # type: ignore[attr-defined]
    assert org_client.post(f"/api/trips/{trip['id']}/organize", headers=alice_headers).status_code == 503


def test_lifespan_ensures_organization_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """FastAPI lifespan should ensure trip_organizations indexes when MongoDB is connected."""
    settings = _make_settings(upload_root)
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("main.mongodb_manager.connect", lambda _s: True)
    monkeypatch.setattr("main.mongodb_manager.get_database", lambda: fake_db)
    monkeypatch.setattr("main.mongodb_manager.close", lambda: None)
    monkeypatch.setattr("main.ensure_highlight_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_location_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_story_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_journal_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_embedding_indexes", lambda _db: None)

    app = create_app()
    with TestClient(app):
        pass

    index_names = [
        kwargs["name"] for _, kwargs in fake_db[TRIP_ORGANIZATIONS_COLLECTION].indexes
    ]
    assert TRIP_ORGANIZATIONS_TRIP_UNIQUE_INDEX_NAME in index_names
    assert TRIP_ORGANIZATIONS_USER_TRIP_INDEX_NAME in index_names


def test_presentation_assemble_update_and_export_pdf(
    org_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Presentation endpoints assemble real slides, persist theme/poster edits, and export PDF."""
    _, headers, trip = _register_and_create_trip(org_client)
    img_bytes = _create_jpeg_bytes(color=(30, 140, 220), exif_dt="2026:12:10 09:00:00")
    up = org_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("temple.jpg", img_bytes, "image/jpeg"))],
        headers=headers,
    )
    assert up.status_code == 201
    photo_id = up.json()[0]["id"]

    # Add missing collections to FakeDatabase for presentation lookup
    from tests.test_organization import FakeCollection

    fake_db.collections.setdefault("trip_highlights", FakeCollection())
    fake_db.collections.setdefault("memory_locations", FakeCollection())

    pres = org_client.get(f"/api/trips/{trip['id']}/presentation", headers=headers)
    assert pres.status_code == 200
    data = pres.json()
    assert data["slides"][0]["slide_type"] == "title"
    assert data["slides"][-1]["slide_type"] == "closing"
    assert len(data["slides"]) == 3

    upd = org_client.put(
        f"/api/trips/{trip['id']}/presentation",
        json={
            "theme": "adventure",
            "closing_quote": "Every mile tells a story.",
            "poster": {
                "title": "Kyoto Winter Poster",
                "subtitle": "Kyoto, Japan",
                "travel_dates": "2026-12-10 to 2026-12-12",
                "style": "editorial_split",
                "photo_memory_id": photo_id,
            },
        },
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["theme"] == "adventure"
    assert upd.json()["closing_quote"] == "Every mile tells a story."

    pdf_resp = org_client.get(
        f"/api/trips/{trip['id']}/presentation/export/pdf", headers=headers
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

