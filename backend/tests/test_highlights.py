"""Unit and integration tests for Module 5: Smart Memory Highlights."""

from collections.abc import Generator
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from PIL import ExifTags, Image
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.highlight import (
    TRIP_HIGHLIGHTS_COLLECTION,
    UserSelectionStatus,
)
from app.models.image_analysis import IMAGE_ANALYSES_COLLECTION, AnalysisStatus
from app.models.memory import MEMORIES_COLLECTION
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.smart_highlights.highlight_repository import (
    TRIP_HIGHLIGHTS_TRIP_DAY_SCORE_INDEX_NAME,
    TRIP_HIGHLIGHTS_TRIP_MEMORY_UNIQUE_INDEX_NAME,
    ensure_highlight_indexes,
)
from app.services.smart_highlights.quality import assess_photo_quality
from main import create_app

TEST_JWT_SECRET = "unit-test-highlights-jwt-secret-key-do-not-use-in-prod"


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
            TRIP_HIGHLIGHTS_COLLECTION: FakeCollection(),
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
        "highlight_default_per_day": 3,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_textured_jpeg(
    size: tuple[int, int] = (240, 180),
    sharp: bool = True,
    brightness: int = 128,
    exif_dt: str | None = "2026:12:10 10:00:00",
    seed: int = 42,
) -> bytes:
    """Create a synthetic JPEG with controllable sharpness, resolution, and exposure."""
    w, h = size
    rng = np.random.default_rng(seed)
    base = np.full((h, w, 3), brightness, dtype=np.int16)
    if sharp:
        # High-frequency checkerboard/texture for high Laplacian variance
        noise = rng.integers(-60, 61, size=(h, w, 3), dtype=np.int16)
        arr = np.clip(base + noise, 0, 255).astype(np.uint8)
    else:
        noise = rng.integers(-25, 26, size=(h, w, 3), dtype=np.int16)
        arr = np.clip(base + noise, 0, 255).astype(np.uint8)
        arr = cv2.GaussianBlur(arr, (21, 21), 8.0)

    image = Image.fromarray(arr[:, :, ::-1], mode="RGB")
    buf = BytesIO()
    if exif_dt is not None:
        exif = Image.Exif()
        exif[0x0132] = exif_dt
        exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
        exif_ifd[0x9003] = exif_dt
        image.save(buf, format="JPEG", exif=exif.tobytes(), quality=95)
    else:
        image.save(buf, format="JPEG", quality=95)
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
def hl_client(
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
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    trip_resp = client.post(
        "/api/trips",
        json={
            "title": "Highlight Trip",
            "destination": "Kyoto",
            "start_date": start_date,
            "end_date": end_date,
            "description": "Autumn memories",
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


def test_ensure_highlight_indexes_creates_expected_indexes(fake_db: FakeDatabase) -> None:
    """ensure_highlight_indexes must create unique (trip_id, memory_id) and day-score indexes."""
    names = ensure_highlight_indexes(fake_db)  # type: ignore[arg-type]
    assert names == [
        TRIP_HIGHLIGHTS_TRIP_MEMORY_UNIQUE_INDEX_NAME,
        TRIP_HIGHLIGHTS_TRIP_DAY_SCORE_INDEX_NAME,
    ]
    recorded = fake_db[TRIP_HIGHLIGHTS_COLLECTION].indexes
    assert recorded[0][0] == [("trip_id", ASCENDING), ("memory_id", ASCENDING)]
    assert recorded[0][1]["unique"] is True
    assert recorded[1][0] == [
        ("trip_id", ASCENDING),
        ("day_number", ASCENDING),
        ("final_score", DESCENDING),
    ]


def test_quality_assessment_blur_resolution_exposure_portrait_and_corrupt(
    upload_root: Path,
) -> None:
    """Quality assessment scores blur, resolution, exposure, portrait, and corrupt files safely."""
    sharp_path = upload_root / "sharp.jpg"
    blur_path = upload_root / "blur.jpg"
    dark_portrait_path = upload_root / "dark_portrait.jpg"
    high_res_path = upload_root / "highres.jpg"
    corrupt_path = upload_root / "corrupt.jpg"

    sharp_path.write_bytes(_create_textured_jpeg(size=(300, 200), sharp=True, brightness=130))
    blur_path.write_bytes(_create_textured_jpeg(size=(300, 200), sharp=False, brightness=130))
    dark_portrait_path.write_bytes(_create_textured_jpeg(size=(180, 320), sharp=True, brightness=25))
    high_res_path.write_bytes(_create_textured_jpeg(size=(1200, 900), sharp=True, brightness=130))
    corrupt_path.write_bytes(b"not-a-valid-jpeg")

    q_sharp = assess_photo_quality(upload_root, "sharp.jpg")
    q_blur = assess_photo_quality(upload_root, "blur.jpg")
    q_dark_portrait = assess_photo_quality(upload_root, "dark_portrait.jpg")
    q_high_res = assess_photo_quality(upload_root, "highres.jpg")
    q_corrupt = assess_photo_quality(upload_root, "corrupt.jpg")
    q_missing = assess_photo_quality(upload_root, "does_not_exist.jpg")

    assert 0.0 <= q_sharp.quality_score <= 100.0
    assert q_sharp.sharpness_score > q_blur.sharpness_score
    assert q_high_res.resolution_score > q_sharp.resolution_score
    # Dark portrait photo is still usable and not rejected (usability_score == 100)
    assert q_dark_portrait.is_readable is True
    assert q_dark_portrait.usability_score == 100.0
    assert q_dark_portrait.exposure_score < q_sharp.exposure_score

    assert q_corrupt.is_readable is False
    assert q_corrupt.quality_score == 0.0
    assert q_missing.is_readable is False
    assert q_missing.quality_score == 0.0


def test_generate_highlights_ranking_duplicates_diversity_and_missing_analysis(
    hl_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Highlights avoid exact duplicates, promote diversity, exclude notes, and handle missing AI."""
    user, headers, trip = _register_and_create_trip(
        hl_client, start_date="2026-12-10", end_date="2026-12-11"
    )

    p_landmark = _create_textured_jpeg(size=(400, 300), sharp=True, seed=1, exif_dt="2026:12:10 09:00:00")
    p_beach = _create_textured_jpeg(size=(400, 300), sharp=True, seed=2, exif_dt="2026:12:10 11:00:00")
    p_food = _create_textured_jpeg(size=(400, 300), sharp=True, seed=3, exif_dt="2026:12:10 13:00:00")
    p_no_ai = _create_textured_jpeg(size=(200, 150), sharp=False, seed=4, exif_dt="2026:12:10 15:00:00")

    # Upload 4 unique photos + 1 exact duplicate of p_landmark with a different filename
    up = hl_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("temple.jpg", p_landmark, "image/jpeg")),
            ("files", ("temple_copy.jpg", p_landmark, "image/jpeg")),
            ("files", ("beach.jpg", p_beach, "image/jpeg")),
            ("files", ("ramen.jpg", p_food, "image/jpeg")),
            ("files", ("un_analyzed.jpg", p_no_ai, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    photos = up.json()

    # Add a note on Day 1 -> must NOT appear as a photo highlight
    note_resp = hl_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Day 1 note", "content": "Walked around Kyoto."},
        headers=headers,
    )
    assert note_resp.status_code == 201

    _insert_analysis(
        fake_db,
        photos[0]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "Historic red temple shrine surrounded by trees.",
            "caption": "Red temple shrine.",
            "objects_detected": ["lantern", "gate"],
            "buildings_and_landmarks": ["Kiyomizu Temple"],
            "natural_elements": ["trees"],
            "activities": ["sightseeing"],
            "possible_location": "Kyoto",
            "confidence": "high",
        },
    )
    _insert_analysis(
        fake_db,
        photos[2]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "Sandy beach shoreline with ocean waves.",
            "caption": "Ocean shoreline.",
            "objects_detected": ["waves"],
            "buildings_and_landmarks": [],
            "natural_elements": ["beach", "ocean"],
            "activities": ["swimming"],
            "possible_location": "Coast",
            "confidence": "high",
        },
    )
    _insert_analysis(
        fake_db,
        photos[3]["id"],
        trip["id"],
        user["id"],
        {
            "scene_description": "Hot bowl of ramen at a local restaurant.",
            "caption": "Ramen lunch.",
            "objects_detected": ["bowl", "chopsticks"],
            "buildings_and_landmarks": [],
            "natural_elements": [],
            "activities": ["dining"],
            "confidence": "high",
        },
    )
    # photos[4] intentionally has no AI analysis -> handled gracefully

    gen = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/generate",
        json={"count_per_day": 3},
        headers=headers,
    )
    assert gen.status_code == 200
    body = gen.json()

    assert body["count_per_day"] == 3
    assert len(body["days"]) == 1
    day1 = body["days"][0]
    assert len(day1["recommended"]) == 3
    rec_ids = {item["memory_id"] for item in day1["recommended"]}

    # Exact duplicate (temple_copy) must not be recommended alongside temple
    assert not ({photos[0]["id"], photos[1]["id"]}.issubset(rec_ids))
    # Note must not be in highlights
    all_ids = rec_ids | {item["memory_id"] for item in day1["candidates"]}
    assert note_resp.json()["id"] not in all_ids
    # Diverse high-scoring photos (temple, beach, ramen) should be selected
    assert rec_ids == {photos[0]["id"], photos[2]["id"], photos[3]["id"]}
    for item in day1["recommended"]:
        assert 0.0 <= item["final_score"] <= 100.0
        assert len(item["reasons"]) >= 1


def test_configurable_count_and_fewer_eligible_photos_and_empty_trip(
    hl_client: TestClient,
) -> None:
    """Handles empty trips, configurable count_per_day, and days with fewer than 3 photos."""
    _, headers, trip = _register_and_create_trip(hl_client)

    # Empty trip -> 0 recommendations
    empty_gen = hl_client.post(f"/api/trips/{trip['id']}/highlights/generate", headers=headers)
    assert empty_gen.status_code == 200
    assert empty_gen.json()["total_recommended"] == 0
    assert empty_gen.json()["days"] == []

    # Upload 2 photos on Day 1 -> requesting 3 must only return 2
    p1 = _create_textured_jpeg(seed=10, exif_dt="2026:12:10 10:00:00")
    p2 = _create_textured_jpeg(seed=11, exif_dt="2026:12:10 11:00:00")
    up = hl_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("p1.jpg", p1, "image/jpeg")),
            ("files", ("p2.jpg", p2, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201

    gen3 = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/generate",
        json={"count_per_day": 3},
        headers=headers,
    )
    assert gen3.status_code == 200
    assert gen3.json()["total_recommended"] == 2

    gen1 = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/generate",
        json={"count_per_day": 1},
        headers=headers,
    )
    assert gen1.status_code == 200
    assert gen1.json()["total_recommended"] == 1
    assert len(gen1.json()["days"][0]["candidates"]) == 1


def test_accept_reject_replace_and_preserve_user_decisions_on_regeneration(
    hl_client: TestClient,
) -> None:
    """User accept/reject/replace decisions work and are preserved across regeneration."""
    _, headers, trip = _register_and_create_trip(hl_client)
    photos_bytes = [
        _create_textured_jpeg(seed=20 + i, exif_dt="2026:12:10 10:00:00")
        for i in range(4)
    ]
    up = hl_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[( "files", (f"p{i}.jpg", b, "image/jpeg")) for i, b in enumerate(photos_bytes)],
        headers=headers,
    )
    assert up.status_code == 201

    gen = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/generate",
        json={"count_per_day": 2},
        headers=headers,
    )
    assert gen.status_code == 200
    day1 = gen.json()["days"][0]
    rec0 = day1["recommended"][0]["memory_id"]
    rec1 = day1["recommended"][1]["memory_id"]
    cand0 = day1["candidates"][0]["memory_id"]

    # Accept rec0
    acc = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/{rec0}/accept", headers=headers
    )
    assert acc.status_code == 200
    assert acc.json()["user_selection_status"] == UserSelectionStatus.ACCEPTED.value

    # Reject rec1
    rej = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/{rec1}/reject", headers=headers
    )
    assert rej.status_code == 200
    assert rej.json()["user_selection_status"] == UserSelectionStatus.REJECTED.value

    # Replace rec0 with cand0
    rep = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/1/replace",
        json={"old_memory_id": rec0, "new_memory_id": cand0},
        headers=headers,
    )
    assert rep.status_code == 200
    rep_rec_ids = {item["memory_id"] for item in rep.json()["recommended"]}
    assert cand0 in rep_rec_ids
    assert rec0 not in rep_rec_ids

    # Accepted endpoint returns cand0
    accepted = hl_client.get(f"/api/trips/{trip['id']}/highlights/accepted", headers=headers)
    assert accepted.status_code == 200
    assert [item["memory_id"] for item in accepted.json()] == [cand0]

    # Regenerate with preserve_user_decisions=True -> cand0 stays accepted, rec1 stays rejected
    regen = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/generate",
        json={"count_per_day": 2, "preserve_user_decisions": True},
        headers=headers,
    )
    assert regen.status_code == 200
    accepted_after = hl_client.get(
        f"/api/trips/{trip['id']}/highlights/accepted", headers=headers
    )
    assert [item["memory_id"] for item in accepted_after.json()] == [cand0]

    # Day retrieval endpoint
    day_get = hl_client.get(f"/api/trips/{trip['id']}/highlights/1", headers=headers)
    assert day_get.status_code == 200
    assert day_get.json()["day_number"] == 1


def test_highlights_auth_ownership_invalid_ids_and_db_failures(
    hl_client: TestClient,
) -> None:
    """Enforces auth (401), ownership (403), invalid IDs (400/404), and DB outages (503)."""
    _, alice_headers, trip = _register_and_create_trip(hl_client, "Alice", "alice@example.com")
    _, bob_headers, _ = _register_and_create_trip(hl_client, "Bob", "bob@example.com")

    # Unauthenticated -> 401
    assert hl_client.post(f"/api/trips/{trip['id']}/highlights/generate").status_code == 401
    assert hl_client.get(f"/api/trips/{trip['id']}/highlights").status_code == 401
    assert hl_client.get(f"/api/trips/{trip['id']}/highlights/accepted").status_code == 401

    # Ownership -> 403
    assert (
        hl_client.post(
            f"/api/trips/{trip['id']}/highlights/generate", headers=bob_headers
        ).status_code
        == 403
    )
    assert (
        hl_client.get(
            f"/api/trips/{trip['id']}/highlights", headers=bob_headers
        ).status_code
        == 403
    )
    assert (
        hl_client.get(
            f"/api/trips/{trip['id']}/highlights/accepted", headers=bob_headers
        ).status_code
        == 403
    )

    # Invalid IDs -> 400; missing -> 404
    assert (
        hl_client.post(
            "/api/trips/bad-id/highlights/generate", headers=alice_headers
        ).status_code
        == 400
    )
    assert (
        hl_client.get(
            f"/api/trips/{trip['id']}/highlights/0", headers=alice_headers
        ).status_code
        == 400
    )
    assert (
        hl_client.post(
            f"/api/trips/{trip['id']}/highlights/bad-mem-id/accept", headers=alice_headers
        ).status_code
        == 400
    )
    assert (
        hl_client.post(
            f"/api/trips/{trip['id']}/highlights/{ObjectId()}/accept", headers=alice_headers
        ).status_code
        == 404
    )

    # DB unavailable -> 503
    hl_client.app.dependency_overrides[get_database] = lambda: None  # type: ignore[attr-defined]
    assert (
        hl_client.post(
            f"/api/trips/{trip['id']}/highlights/generate", headers=alice_headers
        ).status_code
        == 503
    )


def test_lifespan_ensures_highlight_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """FastAPI lifespan should ensure trip_highlights indexes when MongoDB is connected."""
    settings = _make_settings(upload_root)
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("main.mongodb_manager.connect", lambda _s: True)
    monkeypatch.setattr("main.mongodb_manager.get_database", lambda: fake_db)
    monkeypatch.setattr("main.mongodb_manager.close", lambda: None)
    monkeypatch.setattr("main.ensure_organization_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_location_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_story_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_journal_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_embedding_indexes", lambda _db: None)

    app = create_app()
    with TestClient(app):
        pass

    index_names = [
        kwargs["name"] for _, kwargs in fake_db[TRIP_HIGHLIGHTS_COLLECTION].indexes
    ]
    assert TRIP_HIGHLIGHTS_TRIP_MEMORY_UNIQUE_INDEX_NAME in index_names
    assert TRIP_HIGHLIGHTS_TRIP_DAY_SCORE_INDEX_NAME in index_names


def test_add_unscored_gallery_photo_and_preserve_on_regenerate(
    hl_client: TestClient,
) -> None:
    """Manually adding an unscored gallery photo creates an ACCEPTED highlight and regeneration preserves it."""
    _, headers, trip = _register_and_create_trip(
        hl_client, name="Manual User", email="manual@example.com"
    )
    p1 = _create_textured_jpeg(size=(400, 300), sharp=True, seed=10, exif_dt="2026:12:10 10:00:00")
    up1 = hl_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("day1_initial.jpg", p1, "image/jpeg"))],
        headers=headers,
    )
    assert up1.status_code == 201
    m1_id = up1.json()[0]["id"]

    # Generate initial highlights with only p1
    gen1 = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/generate",
        json={"count_per_day": 1},
        headers=headers,
    )
    assert gen1.status_code == 200

    # Upload a second photo after initial generation (unscored in trip_highlights)
    p2 = _create_textured_jpeg(size=(200, 150), sharp=False, seed=11, exif_dt="2026:12:10 14:00:00")
    up2 = hl_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("day1_later.jpg", p2, "image/jpeg"))],
        headers=headers,
    )
    assert up2.status_code == 201
    m2_id = up2.json()[0]["id"]

    # Add unscored photo to highlights and remove the first photo
    add_res = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/{m2_id}/accept",
        headers=headers,
    )
    assert add_res.status_code == 200
    assert add_res.json()["user_selection_status"] == "accepted"

    rem_res = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/{m1_id}/reject",
        headers=headers,
    )
    assert rem_res.status_code == 200
    assert rem_res.json()["user_selection_status"] == "rejected"

    # Regenerate highlights: user-added m2 must stay, user-removed m1 must not return
    gen2 = hl_client.post(
        f"/api/trips/{trip['id']}/highlights/generate",
        json={"count_per_day": 1, "preserve_user_decisions": True},
        headers=headers,
    )
    assert gen2.status_code == 200
    rec_ids = [item["memory_id"] for item in gen2.json()["days"][0]["recommended"]]
    assert m2_id in rec_ids
    assert m1_id not in rec_ids

