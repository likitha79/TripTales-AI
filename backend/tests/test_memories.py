"""Unit and integration tests for Multimodal Memory Upload and Processing (mocked MongoDB)."""

from collections.abc import Generator
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from PIL import ExifTags, Image
from PIL.TiffImagePlugin import IFDRational
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.memory import MEMORIES_COLLECTION
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.media.memory_repository import (
    MEMORIES_TRIP_CREATED_INDEX_NAME,
    MEMORIES_TRIP_TYPE_CREATED_INDEX_NAME,
    ensure_memory_indexes,
)
from main import create_app

TEST_JWT_SECRET = "unit-test-memories-jwt-secret-key-do-not-use-in-prod"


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
        return_document: Any = None,
    ) -> dict[str, Any] | None:
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                if "$set" in update:
                    doc.update(update["$set"])
                return dict(doc)
        return None

    def delete_one(self, query: dict[str, Any]) -> Any:
        for oid, doc in list(self.docs.items()):
            if all(doc.get(k) == v for k, v in query.items()):
                del self.docs[oid]
                return MagicMock(deleted_count=1)
        return MagicMock(deleted_count=0)

    def delete_many(self, query: dict[str, Any]) -> Any:
        removed = 0
        for oid, doc in list(self.docs.items()):
            if all(doc.get(k) == v for k, v in query.items()):
                del self.docs[oid]
                removed += 1
        return MagicMock(deleted_count=removed)


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {
            USERS_COLLECTION: FakeCollection(unique_email=True),
            TRIPS_COLLECTION: FakeCollection(),
            MEMORIES_COLLECTION: FakeCollection(),
            "image_analyses": FakeCollection(),
            "memory_locations": FakeCollection(),
            "trip_highlights": FakeCollection(),
            "memory_embeddings": FakeCollection(),
            "trip_organizations": FakeCollection(),
            "refresh_sessions": FakeCollection(),
            "social_posts": FakeCollection(),
        }

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections[name]

    def delete_many_compat(self, name: str, query: dict[str, Any]) -> None:
        pass


def _make_settings(upload_dir: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "mongodb_uri": None,
        "jwt_secret_key": TEST_JWT_SECRET,
        "jwt_algorithm": "HS256",
        "jwt_access_token_expire_minutes": 60,
        "upload_dir": str(upload_dir),
        "max_photo_size_mb": 1,
        "max_video_size_mb": 5,
        "max_photos_per_upload": 5,
        "video_max_frames": 3,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_image_bytes(
    fmt: str = "PNG",
    size: tuple[int, int] = (40, 30),
    with_exif: bool = False,
) -> bytes:
    image = Image.new("RGB", size, color=(70, 130, 180))
    buf = BytesIO()
    if with_exif and fmt == "JPEG":
        exif = Image.Exif()
        exif[0x010F] = "Canon"  # Make
        exif[0x0110] = "EOS R5"  # Model
        exif[0x0132] = "2026:10:12 09:30:45"  # DateTime
        exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
        exif_ifd[0x9003] = "2026:10:12 09:30:45"  # DateTimeOriginal
        gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps_ifd[1] = "N"
        gps_ifd[2] = (IFDRational(35, 1), IFDRational(0, 1), IFDRational(36, 1))  # 35.01
        gps_ifd[3] = "E"
        gps_ifd[4] = (IFDRational(135, 1), IFDRational(45, 1), IFDRational(0, 1))  # 135.75
        image.save(buf, format=fmt, exif=exif.tobytes())
    else:
        image.save(buf, format=fmt)
    return buf.getvalue()


def _create_mp4_bytes(tmp_path: Path, frames: int = 9) -> bytes:
    video_path = tmp_path / "sample_source.mp4"
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(video_path), fourcc, 10.0, (64, 48))
    try:
        assert writer.isOpened()
        for i in range(frames):
            frame = np.full((48, 64, 3), (i * 25 % 255, 120, 200), dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()
    return video_path.read_bytes()


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def upload_root(tmp_path: Path) -> Path:
    root = tmp_path / "uploads"
    root.mkdir()
    return root


@pytest.fixture
def memory_client(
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


def _setup_user_and_trip(
    client: TestClient,
    name: str,
    email: str,
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    reg = client.post(
        "/api/auth/register",
        json={"full_name": name, "email": email, "password": "StrongPass!123"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPass!123"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    trip = client.post(
        "/api/trips",
        json={
            "title": f"{name} Trip",
            "destination": "Kyoto",
            "start_date": "2026-10-10",
            "end_date": "2026-10-15",
            "description": "Autumn journey",
        },
        headers=headers,
    )
    assert trip.status_code == 201
    return reg.json(), headers, trip.json()


def test_ensure_memory_indexes_creates_expected_indexes(fake_db: FakeDatabase) -> None:
    """ensure_memory_indexes should create trip and type compound indexes."""
    created = ensure_memory_indexes(fake_db)  # type: ignore[arg-type]

    assert created == [MEMORIES_TRIP_CREATED_INDEX_NAME, MEMORIES_TRIP_TYPE_CREATED_INDEX_NAME]
    keys = [entry[0] for entry in fake_db[MEMORIES_COLLECTION].indexes]
    assert [("trip_id", ASCENDING), ("created_at", DESCENDING)] in keys
    assert [
        ("trip_id", ASCENDING),
        ("memory_type", ASCENDING),
        ("created_at", DESCENDING),
    ] in keys


def test_upload_multiple_photos_with_exif_and_without_exif(
    memory_client: TestClient,
    upload_root: Path,
) -> None:
    """Uploading multiple photos extracts EXIF when present and handles missing EXIF safely."""
    user, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")

    jpeg_with_exif = _create_image_bytes("JPEG", with_exif=True)
    png_no_exif = _create_image_bytes("PNG", with_exif=False)
    webp_no_exif = _create_image_bytes("WEBP", with_exif=False)

    response = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("../../temple_exif.jpg", jpeg_with_exif, "image/jpeg")),
            ("files", ("street.png", png_no_exif, "image/png")),
            ("files", ("tea.webp", webp_no_exif, "image/webp")),
        ],
        headers=headers,
    )

    assert response.status_code == 201
    items = response.json()
    assert len(items) == 3

    jpg_item, png_item, webp_item = items
    assert jpg_item["memory_type"] == "photo"
    assert jpg_item["user_id"] == user["id"]
    assert jpg_item["trip_id"] == trip["id"]
    assert jpg_item["original_filename"] == "temple_exif.jpg"
    assert ".." not in jpg_item["storage_path"]
    assert str(upload_root) not in jpg_item["storage_path"]
    assert jpg_item["storage_path"].startswith(f"users/{user['id']}/trips/{trip['id']}/photos/")
    assert jpg_item["storage_path"].endswith(".jpg")
    assert jpg_item["metadata"]["has_exif"] is True
    assert jpg_item["metadata"]["camera"] == {"make": "Canon", "model": "EOS R5"}
    assert jpg_item["metadata"]["captured_at"] == "2026-10-12T09:30:45"
    assert jpg_item["metadata"]["gps"] == {
        "latitude": 35.01,
        "longitude": 135.75,
        "altitude": None,
    }
    assert (upload_root / jpg_item["storage_path"]).exists()
    assert "_id" not in jpg_item

    # Missing EXIF handled gracefully
    assert png_item["metadata"]["has_exif"] is False
    assert png_item["metadata"]["captured_at"] is None
    assert png_item["metadata"]["camera"] is None
    assert png_item["metadata"]["gps"] is None
    assert webp_item["metadata"]["format"] == "WEBP"
    assert webp_item["metadata"]["has_exif"] is False


def test_upload_photo_rejects_unsupported_type_and_spoofed_content(
    memory_client: TestClient,
    upload_root: Path,
) -> None:
    """Unsupported extensions, MIME types, empty files, and spoofed content must fail with 400."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")

    bad_ext = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("anim.gif", b"GIF89a", "image/gif"))],
        headers=headers,
    )
    assert bad_ext.status_code == 400

    bad_mime = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("photo.jpg", b"abc", "text/plain"))],
        headers=headers,
    )
    assert bad_mime.status_code == 400

    empty_file = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("empty.png", b"", "image/png"))],
        headers=headers,
    )
    assert empty_file.status_code == 400

    spoofed = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("fake.jpg", b"not-actually-an-image", "image/jpeg"))],
        headers=headers,
    )
    assert spoofed.status_code == 400

    mismatch = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("wrong_ext.jpg", _create_image_bytes("PNG"), "image/jpeg"))],
        headers=headers,
    )
    assert mismatch.status_code == 400

    # No orphan files should remain on disk after rejected uploads.
    assert [p for p in upload_root.rglob("*") if p.is_file()] == []


def test_upload_oversized_photo_returns_413_and_cleans_up(
    memory_client: TestClient,
    upload_root: Path,
) -> None:
    """Photos exceeding MAX_PHOTO_SIZE_MB (1 MB in test fixture) must return 413."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    oversized_bytes = b"\xff\xd8\xff\xe0" + b"0" * (1024 * 1024 + 512)

    response = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("huge.jpg", oversized_bytes, "image/jpeg"))],
        headers=headers,
    )

    assert response.status_code == 413
    assert [p for p in upload_root.rglob("*") if p.is_file()] == []


def test_upload_video_extracts_metadata_and_frames(
    memory_client: TestClient,
    upload_root: Path,
    tmp_path: Path,
) -> None:
    """Uploading a valid MP4 video should persist metadata and extract representative frames."""
    user, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    video_bytes = _create_mp4_bytes(tmp_path, frames=9)

    response = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("../kyoto_walk.mp4", video_bytes, "video/mp4")},
        headers=headers,
    )

    assert response.status_code == 201
    item = response.json()
    assert item["memory_type"] == "video"
    assert item["original_filename"] == "kyoto_walk.mp4"
    assert item["storage_path"].startswith(f"users/{user['id']}/trips/{trip['id']}/videos/")
    assert item["storage_path"].endswith(".mp4")
    assert (upload_root / item["storage_path"]).exists()

    meta = item["metadata"]
    assert meta["width"] == 64
    assert meta["height"] == 48
    assert meta["extracted_frame_count"] == 3
    assert len(meta["frames"]) == 3
    for frame_info in meta["frames"]:
        frame_path = upload_root / frame_info["storage_path"]
        assert frame_path.exists()
        assert frame_info["storage_path"].endswith(".jpg")


def test_upload_video_rejects_invalid_and_oversized_files(
    memory_client: TestClient,
    upload_root: Path,
) -> None:
    """Invalid extensions, corrupt MP4 bytes, and oversized videos must fail cleanly."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")

    bad_ext = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("clip.avi", b"RIFF", "video/x-msvideo")},
        headers=headers,
    )
    assert bad_ext.status_code == 400

    corrupt = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("corrupt.mp4", b"not-a-valid-video", "video/mp4")},
        headers=headers,
    )
    assert corrupt.status_code == 400

    oversized = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("too_big.mp4", b"0" * (5 * 1024 * 1024 + 100), "video/mp4")},
        headers=headers,
    )
    assert oversized.status_code == 413

    assert [p for p in upload_root.rglob("*") if p.is_file()] == []


def test_create_note_and_filter_memories_by_type(
    memory_client: TestClient,
    tmp_path: Path,
) -> None:
    """Notes and media should be retrievable together and filterable by memory_type."""
    user, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")

    # Add photo, video, and note
    p_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("sunset.png", _create_image_bytes("PNG"), "image/png"))],
        headers=headers,
    )
    assert p_resp.status_code == 201

    v_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("clip.mp4", _create_mp4_bytes(tmp_path, frames=6), "video/mp4")},
        headers=headers,
    )
    assert v_resp.status_code == 201

    n_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "  Evening Ramen  ", "content": "  Best bowl near Pontocho Alley!  "},
        headers=headers,
    )
    assert n_resp.status_code == 201
    note = n_resp.json()
    assert note["memory_type"] == "note"
    assert note["title"] == "Evening Ramen"
    assert note["note_text"] == "Best bowl near Pontocho Alley!"
    assert note["user_id"] == user["id"]
    assert note["trip_id"] == trip["id"]
    assert "created_at" in note and "updated_at" in note
    assert "_id" not in note

    # Blank note rejected
    bad_note = memory_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"content": "   "},
        headers=headers,
    )
    assert bad_note.status_code == 422

    # Unfiltered listing returns all 3
    all_resp = memory_client.get(f"/api/trips/{trip['id']}/memories", headers=headers)
    assert all_resp.status_code == 200
    assert len(all_resp.json()) == 3

    # Filtered listings
    for expected_type in ("photo", "video", "note"):
        filtered = memory_client.get(
            f"/api/trips/{trip['id']}/memories?memory_type={expected_type}",
            headers=headers,
        )
        assert filtered.status_code == 200
        results = filtered.json()
        assert len(results) == 1
        assert results[0]["memory_type"] == expected_type


def test_memory_endpoints_enforce_ownership_and_auth(
    memory_client: TestClient,
    upload_root: Path,
) -> None:
    """Other users and unauthenticated requests must be blocked with 403 / 401."""
    _, _, alice_trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    _, bob_headers, _ = _setup_user_and_trip(memory_client, "Bob", "bob@example.com")

    trip_id = alice_trip["id"]
    img_bytes = _create_image_bytes("PNG")

    # Ownership restrictions (Bob cannot access or upload to Alice's trip)
    assert (
        memory_client.post(
            f"/api/trips/{trip_id}/memories/photos",
            files=[("files", ("intrude.png", img_bytes, "image/png"))],
            headers=bob_headers,
        ).status_code
        == 403
    )
    assert (
        memory_client.post(
            f"/api/trips/{trip_id}/memories/videos",
            files={"file": ("intrude.mp4", b"fake", "video/mp4")},
            headers=bob_headers,
        ).status_code
        == 403
    )
    assert (
        memory_client.post(
            f"/api/trips/{trip_id}/memories/notes",
            json={"content": "Should not work"},
            headers=bob_headers,
        ).status_code
        == 403
    )
    assert (
        memory_client.get(f"/api/trips/{trip_id}/memories", headers=bob_headers).status_code == 403
    )
    assert [p for p in upload_root.rglob("*") if p.is_file()] == []

    # Unauthenticated requests -> 401
    assert (
        memory_client.post(
            f"/api/trips/{trip_id}/memories/photos",
            files=[("files", ("anon.png", img_bytes, "image/png"))],
        ).status_code
        == 401
    )
    assert (
        memory_client.post(
            f"/api/trips/{trip_id}/memories/notes",
            json={"content": "Anon note"},
        ).status_code
        == 401
    )
    assert memory_client.get(f"/api/trips/{trip_id}/memories").status_code == 401

    # Invalid / missing trip IDs -> 400 / 404
    assert memory_client.get("/api/trips/bad-id/memories", headers=bob_headers).status_code == 400
    assert (
        memory_client.get(f"/api/trips/{ObjectId()}/memories", headers=bob_headers).status_code
        == 404
    )


def test_lifespan_ensures_memory_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """FastAPI lifespan should ensure user, trip, and memory indexes on startup."""
    settings = _make_settings(upload_root, mongodb_uri="mongodb+srv://mock:mock@cluster.local/")
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)

    with (
        patch.object(mongodb_manager, "connect", MagicMock(return_value=True)),
        patch.object(mongodb_manager, "get_database", MagicMock(return_value=fake_db)),
        patch.object(mongodb_manager, "close"),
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
            mem_keys = [entry[0] for entry in fake_db[MEMORIES_COLLECTION].indexes]
            assert [("trip_id", ASCENDING), ("created_at", DESCENDING)] in mem_keys

    get_settings.cache_clear()


def test_upload_jpeg_extension_and_backslash_traversal_filename(
    memory_client: TestClient,
    upload_root: Path,
) -> None:
    """`.jpeg` files succeed, filenames are UUID hex, and Windows traversal paths are sanitized."""
    import re

    user, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    jpeg_bytes = _create_image_bytes("JPEG", with_exif=False)

    response = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", (r"..\..\windows\system32\shot.jpeg", jpeg_bytes, "image/jpeg"))],
        headers=headers,
    )

    assert response.status_code == 201
    item = response.json()[0]
    assert item["original_filename"] == "shot.jpeg"
    stored_name = Path(item["storage_path"]).name
    assert re.fullmatch(r"[0-9a-f]{32}\.jpeg", stored_name)
    assert item["storage_path"].startswith(f"users/{user['id']}/trips/{trip['id']}/photos/")
    assert (upload_root / item["storage_path"]).exists()
    assert str(upload_root) not in response.text


def test_upload_photos_batch_limit_and_two_phase_rollback(
    memory_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """Batch exceeding MAX_PHOTOS_PER_UPLOAD fails, and failure on photo #2 leaves 0 DB records and 0 files."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    valid_png = _create_image_bytes("PNG")

    too_many = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", (f"img_{i}.png", valid_png, "image/png")) for i in range(6)],
        headers=headers,
    )
    assert too_many.status_code == 400

    # Photo #1 is valid, photo #2 is corrupted -> neither should remain in DB or on disk.
    mixed = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("good.png", valid_png, "image/png")),
            ("files", ("corrupt.png", b"not-a-valid-png", "image/png")),
        ],
        headers=headers,
    )
    assert mixed.status_code == 400
    assert len(fake_db[MEMORIES_COLLECTION].docs) == 0
    assert [p for p in upload_root.rglob("*") if p.is_file()] == []


def test_upload_photo_and_video_rollback_on_db_error(
    memory_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
    tmp_path: Path,
) -> None:
    """If MongoDB insert fails, uploaded photos, videos, and extracted frames are removed."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")

    with patch.object(
        fake_db[MEMORIES_COLLECTION],
        "insert_one",
        side_effect=RuntimeError("simulated DB failure"),
    ):
        with pytest.raises(RuntimeError):
            memory_client.post(
                f"/api/trips/{trip['id']}/memories/photos",
                files=[("files", ("p.png", _create_image_bytes("PNG"), "image/png"))],
                headers=headers,
            )
        with pytest.raises(RuntimeError):
            memory_client.post(
                f"/api/trips/{trip['id']}/memories/videos",
                files={"file": ("v.mp4", _create_mp4_bytes(tmp_path, frames=6), "video/mp4")},
                headers=headers,
            )

    assert len(fake_db[MEMORIES_COLLECTION].docs) == 0
    assert [p for p in upload_root.rglob("*") if p.is_file()] == []


def test_upload_mov_video_and_empty_and_mime_mismatch(
    memory_client: TestClient,
    upload_root: Path,
    tmp_path: Path,
) -> None:
    """Valid `.mov` upload succeeds; empty video and MIME mismatch fail cleanly."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")

    empty_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("empty.mp4", b"", "video/mp4")},
        headers=headers,
    )
    assert empty_resp.status_code == 400

    bad_mime = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("clip.mp4", b"data", "text/plain")},
        headers=headers,
    )
    assert bad_mime.status_code == 400

    mov_bytes = _create_mp4_bytes(tmp_path, frames=4)
    mov_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("vacation.mov", mov_bytes, "video/quicktime")},
        headers=headers,
    )
    assert mov_resp.status_code == 201
    mov_item = mov_resp.json()
    assert mov_item["storage_path"].endswith(".mov")
    assert mov_item["metadata"]["extracted_frame_count"] == 3
    assert (upload_root / mov_item["storage_path"]).exists()


def test_note_without_title_invalid_note_and_empty_listing(
    memory_client: TestClient,
) -> None:
    """Notes work without title, reject invalid content, and empty trips return []."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")

    # Empty trip returns empty list
    empty = memory_client.get(f"/api/trips/{trip['id']}/memories", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    # Invalid memory_type filter returns 422
    bad_filter = memory_client.get(
        f"/api/trips/{trip['id']}/memories?memory_type=audio",
        headers=headers,
    )
    assert bad_filter.status_code == 422

    # Missing content / overly long content rejected with 422
    assert (
        memory_client.post(
            f"/api/trips/{trip['id']}/memories/notes",
            json={"title": "Missing body"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        memory_client.post(
            f"/api/trips/{trip['id']}/memories/notes",
            json={"content": "a" * 5001},
            headers=headers,
        ).status_code
        == 422
    )

    # Note without optional title succeeds
    resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"content": "Quiet morning walk by the river."},
        headers=headers,
    )
    assert resp.status_code == 201
    note = resp.json()
    assert note["title"] is None
    assert note["note_text"] == "Quiet morning walk by the river."
    assert note["metadata"]["character_count"] == len("Quiet morning walk by the river.")


def test_resolve_safe_path_blocks_traversal(upload_root: Path) -> None:
    """resolve_safe_path must reject paths escaping the upload root with HTTP 400."""
    from fastapi import HTTPException

    from app.services.media.storage import resolve_safe_path

    with pytest.raises(HTTPException) as exc_info:
        resolve_safe_path(upload_root, "..", "..", "etc", "passwd")
    assert exc_info.value.status_code == 400


def test_trip_day_persistence_and_exif_preservation(
    memory_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
    tmp_path: Path,
) -> None:
    """Selected trip day should persist on photos, videos, and notes without overwriting EXIF."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    # Default _setup_user_and_trip creates trip 2026-10-10 .. 2026-10-18 (9 days)
    img_bytes = _create_image_bytes("JPEG", with_exif=True)

    photo_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("kyoto.jpg", img_bytes, "image/jpeg"))],
        data={
            "trip_day_number": "4",
            "trip_day_date": "2026-10-13",
            "captions": ["Morning walk at Fushimi Inari"],
        },
        headers=headers,
    )
    assert photo_resp.status_code == 201
    photo = photo_resp.json()[0]
    assert photo["trip_day_number"] == 4
    assert photo["trip_day_date"] == "2026-10-13"
    assert photo["caption"] == "Morning walk at Fushimi Inari"
    # EXIF capture timestamp (2026-10-12) and GPS (35.01, 135.75) remain intact
    assert photo["metadata"]["captured_at"].startswith("2026-10-12")
    assert photo["metadata"]["gps"]["latitude"] == pytest.approx(35.01, abs=0.001)
    assert photo["metadata"]["gps"]["longitude"] == pytest.approx(135.75, abs=0.001)

    mp4_bytes = _create_mp4_bytes(tmp_path)
    video_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("clip.mp4", mp4_bytes, "video/mp4")},
        data={
            "trip_day_number": "5",
            "trip_day_date": "2026-10-14",
            "caption": "River boat ride in Arashiyama",
        },
        headers=headers,
    )
    assert video_resp.status_code == 201
    video = video_resp.json()
    assert video["trip_day_number"] == 5
    assert video["trip_day_date"] == "2026-10-14"
    assert video["caption"] == "River boat ride in Arashiyama"

    note_resp = memory_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={
            "title": "Day 2 Note",
            "content": "Visited Arashiyama.",
            "trip_day_number": 2,
            "trip_day_date": "2026-10-11",
        },
        headers=headers,
    )
    assert note_resp.status_code == 201
    note = note_resp.json()
    assert note["trip_day_number"] == 2
    assert note["trip_day_date"] == "2026-10-11"

    # Organizer resolves selected_trip_day when present, and falls back when absent
    from app.models.memory import MemoryDocument
    from app.services.organization.organizer import resolve_effective_timestamp

    stored_photo = fake_db["memories"].find_one({"_id": ObjectId(photo["id"])})
    assert stored_photo is not None
    eff_date, _, source = resolve_effective_timestamp(MemoryDocument.from_mongo_doc(stored_photo))
    assert eff_date.isoformat() == "2026-10-13"
    assert source == "selected_trip_day"

    # Backward compatibility for memories without trip_day_date
    legacy_doc = dict(stored_photo)
    legacy_doc.pop("trip_day_number", None)
    legacy_doc.pop("trip_day_date", None)
    legacy_date, _, legacy_source = resolve_effective_timestamp(MemoryDocument.from_mongo_doc(legacy_doc))
    assert legacy_date.isoformat() == "2026-10-12"
    assert legacy_source == "exif"


def test_trip_day_validation_rejects_out_of_range_and_mismatched_dates(
    memory_client: TestClient,
    upload_root: Path,
) -> None:
    """Out-of-range day numbers, out-of-range dates, and mismatched day/date pairs return 422."""
    _, headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    img_bytes = _create_image_bytes("PNG")

    # Trip is 2026-10-10 .. 2026-10-18 (9 days); Day 10 is out of range
    out_of_range = memory_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"content": "Invalid day", "trip_day_number": 10},
        headers=headers,
    )
    assert out_of_range.status_code == 422

    # Mismatched date for Day 1 (should be 2026-10-10)
    mismatch = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("test.png", img_bytes, "image/png"))],
        data={"trip_day_number": "1", "trip_day_date": "2026-10-12"},
        headers=headers,
    )
    assert mismatch.status_code == 422

    # Date outside trip range
    outside_date = memory_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"content": "Outside", "trip_day_date": "2026-10-25"},
        headers=headers,
    )
    assert outside_date.status_code == 422


    # Empty or missing captions on photo/video uploads with trip day must return 422
    empty_photo_caption = memory_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("test.png", img_bytes, "image/png"))],
        data={"trip_day_number": "1", "trip_day_date": "2026-10-10", "captions": ["   "]},
        headers=headers,
    )
    assert empty_photo_caption.status_code == 422

    missing_video_caption = memory_client.post(
        f"/api/trips/{trip['id']}/memories/videos",
        files={"file": ("clip.mp4", _create_mp4_bytes(Path(upload_root)), "video/mp4")},
        data={"trip_day_number": "1", "trip_day_date": "2026-10-10", "caption": "  "},
        headers=headers,
    )
    assert missing_video_caption.status_code == 422


def test_attach_and_edit_note_on_media_and_ownership(
    memory_client: TestClient,
    upload_root: Path,
    tmp_path: Path,
) -> None:
    """Notes can attach to owned photos/videos without creating standalone notes, and enforce ownership."""
    _, alice_headers, alice_trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    _, bob_headers, _ = _setup_user_and_trip(memory_client, "Bob", "bob@example.com")
    trip_id = alice_trip["id"]

    img_bytes = _create_image_bytes("PNG")
    photo = memory_client.post(
        f"/api/trips/{trip_id}/memories/photos",
        files=[("files", ("beach.png", img_bytes, "image/png"))],
        data={
            "trip_day_number": "1",
            "trip_day_date": "2026-10-10",
            "captions": ["Initial photo caption"],
        },
        headers=alice_headers,
    ).json()[0]

    mp4_bytes = _create_mp4_bytes(tmp_path)
    video = memory_client.post(
        f"/api/trips/{trip_id}/memories/videos",
        files={"file": ("waves.mp4", mp4_bytes, "video/mp4")},
        data={
            "trip_day_number": "1",
            "trip_day_date": "2026-10-10",
            "caption": "Initial video caption",
        },
        headers=alice_headers,
    ).json()

    # Attach note to photo via POST /notes with target_memory_id
    attached = memory_client.post(
        f"/api/trips/{trip_id}/memories/notes",
        json={
            "content": "Morning swim at the beach.",
            "target_memory_id": photo["id"],
        },
        headers=alice_headers,
    )
    assert attached.status_code == 201
    assert attached.json()["id"] == photo["id"]
    assert attached.json()["note_text"] == "Morning swim at the beach."

    # Edit note on video via PUT /{memory_id}/note
    edited_video = memory_client.put(
        f"/api/trips/{trip_id}/memories/{video['id']}/note",
        json={"note_text": "Sunset waves clip."},
        headers=alice_headers,
    )
    assert edited_video.status_code == 200
    assert edited_video.json()["note_text"] == "Sunset waves clip."

    # Create a standalone note on the same day
    standalone = memory_client.post(
        f"/api/trips/{trip_id}/memories/notes",
        json={
            "title": "Evening Walk",
            "content": "Unattached reflection.",
            "trip_day_number": 1,
            "trip_day_date": "2026-10-10",
        },
        headers=alice_headers,
    )
    assert standalone.status_code == 201
    standalone_id = standalone.json()["id"]

    # Total memories should be 3 (1 photo, 1 video, 1 standalone note — no extra note for attached)
    all_mems = memory_client.get(f"/api/trips/{trip_id}/memories", headers=alice_headers).json()
    assert len(all_mems) == 3

    # Cannot attach note to another note
    bad_attach = memory_client.post(
        f"/api/trips/{trip_id}/memories/notes",
        json={"content": "Nested", "target_memory_id": standalone_id},
        headers=alice_headers,
    )
    assert bad_attach.status_code == 400

    # Ownership check: Bob cannot edit Alice's memory note
    bob_edit = memory_client.put(
        f"/api/trips/{trip_id}/memories/{photo['id']}/note",
        json={"note_text": "Intrude"},
        headers=bob_headers,
    )
    assert bob_edit.status_code == 403


def test_delete_individual_memory_cleans_files_child_records_and_faiss(
    memory_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
    tmp_path: Path,
) -> None:
    """Deleting a single photo/video cleans its file, derived records, and FAISS vector while preserving siblings."""
    alice_user, alice_headers, alice_trip = _setup_user_and_trip(
        memory_client, "Alice", "alice@example.com"
    )
    _, bob_headers, _ = _setup_user_and_trip(memory_client, "Bob", "bob@example.com")
    trip_id = alice_trip["id"]
    user_id = alice_user["id"]

    img_bytes = _create_image_bytes("PNG")
    uploaded_photos = memory_client.post(
        f"/api/trips/{trip_id}/memories/photos",
        files=[
            ("files", ("first.png", img_bytes, "image/png")),
            ("files", ("second.png", img_bytes, "image/png")),
        ],
        data={
            "trip_day_number": "1",
            "trip_day_date": "2026-10-10",
            "captions": ["First photo", "Second photo"],
        },
        headers=alice_headers,
    ).json()
    p1, p2 = uploaded_photos[0], uploaded_photos[1]

    mp4_bytes = _create_mp4_bytes(tmp_path)
    video = memory_client.post(
        f"/api/trips/{trip_id}/memories/videos",
        files={"file": ("clip.mp4", mp4_bytes, "video/mp4")},
        data={
            "trip_day_number": "1",
            "trip_day_date": "2026-10-10",
            "caption": "Day 1 video",
        },
        headers=alice_headers,
    ).json()

    p1_path = upload_root / p1["storage_path"]
    p2_path = upload_root / p2["storage_path"]
    vid_path = upload_root / video["storage_path"]
    assert p1_path.is_file() and p2_path.is_file() and vid_path.is_file()

    # Seed derived records for p1 and p2
    for mid, vec_id in ((p1["id"], 101), (p2["id"], 102)):
        fake_db["image_analyses"].insert_one(
            {"memory_id": ObjectId(mid), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        )
        fake_db["memory_locations"].insert_one(
            {"memory_id": ObjectId(mid), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        )
        fake_db["trip_highlights"].insert_one(
            {"memory_id": ObjectId(mid), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        )
        fake_db["memory_embeddings"].insert_one(
            {
                "memory_id": ObjectId(mid),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
                "vector_id": vec_id,
            }
        )

    fake_db["trip_organizations"].insert_one(
        {
            "trip_id": ObjectId(trip_id),
            "user_id": ObjectId(user_id),
            "daily_summaries": [
                {"day_number": 1, "travel_date": "2026-10-10", "summary": "Day 1", "is_stale": False}
            ],
        }
    )

    mock_store = MagicMock()
    from app.services.embeddings.faiss_store import get_faiss_vector_store

    memory_client.app.dependency_overrides[get_faiss_vector_store] = lambda: mock_store  # type: ignore[attr-defined]

    # Bob cannot delete Alice's photo
    assert (
        memory_client.delete(
            f"/api/trips/{trip_id}/memories/{p1['id']}", headers=bob_headers
        ).status_code
        == 403
    )

    # Invalid / missing memory IDs
    assert (
        memory_client.delete(
            f"/api/trips/{trip_id}/memories/not-an-id", headers=alice_headers
        ).status_code
        == 400
    )
    assert (
        memory_client.delete(
            f"/api/trips/{trip_id}/memories/{ObjectId()}", headers=alice_headers
        ).status_code
        == 404
    )

    # Delete p1
    del_resp = memory_client.delete(
        f"/api/trips/{trip_id}/memories/{p1['id']}", headers=alice_headers
    )
    assert del_resp.status_code == 204
    assert not p1_path.exists()
    assert p2_path.is_file()
    mock_store.remove_vector_ids.assert_called_once_with([101])

    # Derived records for p1 removed, p2 preserved
    assert fake_db["image_analyses"].find_one({"memory_id": ObjectId(p1["id"])}) is None
    assert fake_db["memory_locations"].find_one({"memory_id": ObjectId(p1["id"])}) is None
    assert fake_db["trip_highlights"].find_one({"memory_id": ObjectId(p1["id"])}) is None
    assert fake_db["memory_embeddings"].find_one({"memory_id": ObjectId(p1["id"])}) is None

    assert fake_db["image_analyses"].find_one({"memory_id": ObjectId(p2["id"])}) is not None
    assert fake_db["memory_embeddings"].find_one({"memory_id": ObjectId(p2["id"])}) is not None

    # Day 1 summary marked stale
    org_doc = fake_db["trip_organizations"].find_one({"trip_id": ObjectId(trip_id)})
    assert org_doc is not None
    assert org_doc["daily_summaries"][0]["is_stale"] is True

    # Delete video -> cleans video file & frames
    del_vid = memory_client.delete(
        f"/api/trips/{trip_id}/memories/{video['id']}", headers=alice_headers
    )
    assert del_vid.status_code == 204
    assert not vid_path.exists()
    for frame in video["metadata"]["frames"]:
        assert not (upload_root / frame["storage_path"]).exists()


def test_photo_upload_auto_index_on_upload_flag(
    memory_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """AUTO_INDEX_ON_UPLOAD controls whether photo uploads call sync_single_memory_safely."""
    from unittest.mock import MagicMock

    from app.services.media.dependencies import get_media_service
    from app.services.media.media_service import MediaService
    from app.services.trips.trip_service import TripService

    _, alice_headers, trip = _setup_user_and_trip(memory_client, "Alice", "alice@example.com")
    trip_id = trip["id"]

    # 1. AUTO_INDEX_ON_UPLOAD=false -> skips auto-indexing, logs message, still saves photo & record
    mock_emb_disabled = MagicMock()
    settings_disabled = _make_settings(upload_root, auto_index_on_upload=False)
    trip_svc_disabled = TripService(database=fake_db, settings=settings_disabled)  # type: ignore[arg-type]
    svc_disabled = MediaService(
        database=fake_db,  # type: ignore[arg-type]
        trip_service=trip_svc_disabled,
        settings=settings_disabled,
        embedding_service=mock_emb_disabled,
    )
    memory_client.app.dependency_overrides[get_media_service] = lambda: svc_disabled  # type: ignore[attr-defined]

    with caplog.at_level("INFO"):
        resp_disabled = memory_client.post(
            f"/api/trips/{trip_id}/memories/photos",
            files=[("files", ("no_index.jpg", _create_image_bytes("JPEG"), "image/jpeg"))],
            data={"trip_day_number": "1", "trip_day_date": trip["start_date"], "captions": "Beach morning"},
            headers=alice_headers,
        )

    assert resp_disabled.status_code == 201
    p_disabled = resp_disabled.json()[0]
    assert (upload_root / fake_db["memories"].find_one({"_id": ObjectId(p_disabled["id"])})["storage_path"]).is_file()
    mock_emb_disabled.sync_single_memory_safely.assert_not_called()
    assert "AUTO_INDEX_ON_UPLOAD=false" in caplog.text

    # 2. AUTO_INDEX_ON_UPLOAD=true (default) -> calls sync_single_memory_safely for uploaded photo
    mock_emb_enabled = MagicMock()
    settings_enabled = _make_settings(upload_root, auto_index_on_upload=True)
    trip_svc_enabled = TripService(database=fake_db, settings=settings_enabled)  # type: ignore[arg-type]
    svc_enabled = MediaService(
        database=fake_db,  # type: ignore[arg-type]
        trip_service=trip_svc_enabled,
        settings=settings_enabled,
        embedding_service=mock_emb_enabled,
    )
    memory_client.app.dependency_overrides[get_media_service] = lambda: svc_enabled  # type: ignore[attr-defined]

    resp_enabled = memory_client.post(
        f"/api/trips/{trip_id}/memories/photos",
        files=[("files", ("with_index.jpg", _create_image_bytes("JPEG"), "image/jpeg"))],
        data={"trip_day_number": "1", "trip_day_date": trip["start_date"], "captions": "Beach sunset"},
        headers=alice_headers,
    )

    assert resp_enabled.status_code == 201
    p_enabled = resp_enabled.json()[0]
    mock_emb_enabled.sync_single_memory_safely.assert_called_once_with(
        trip_id, p_enabled["id"], p_enabled["user_id"]
    )


def test_photo_upload_disabled_auto_index_does_not_import_heavy_ml_models(
    upload_root: Path,
) -> None:
    """In a fresh interpreter, importing main and getting MediaService with AUTO_INDEX_ON_UPLOAD=false loads zero heavy ML models."""
    import subprocess
    import sys

    script = f"""
import sys
from pathlib import Path
from app.core.config import Settings
from app.services.media.dependencies import _get_optional_embedding_service
from app.services.embeddings.faiss_store import FaissVectorStore
import main

settings = Settings(_env_file=None, app_env='production', auto_index_on_upload=False, upload_dir=r'{upload_root}', faiss_index_dir=r'{upload_root / "faiss"}')
store = FaissVectorStore(Path(settings.faiss_index_dir))
emb = _get_optional_embedding_service(None, None, settings, store)
assert emb is None, 'Expected embedding service to be None when AUTO_INDEX_ON_UPLOAD=false'

forbidden = ['torch', 'sentence_transformers', 'transformers', 'insightface', 'onnx', 'onnxruntime', 'faiss', 'sklearn', 'scipy', 'cv2']
loaded = [m for m in forbidden if m in sys.modules]
assert not loaded, f'Heavy ML modules imported unexpectedly: {{loaded}}'
print('OK: no heavy ML modules loaded')
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(Path(__file__).resolve().parent.parent),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"Subprocess failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "OK: no heavy ML modules loaded" in proc.stdout


def test_cloudinary_photo_upload_retrieve_failure_and_delete(
    memory_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cloudinary uploads store secure URL/public_id, retrieve safely, handle errors, and delete cleanly."""
    from unittest.mock import MagicMock

    from app.services.media.cloudinary_storage import (
        CloudinaryStorageError,
        CloudinaryUploadResult,
    )
    from app.services.media.dependencies import get_media_service
    from app.services.media.media_service import MediaService
    from app.services.trips.trip_service import TripService

    _, alice_headers, trip = _setup_user_and_trip(memory_client, "Alice", "cloud@example.com")
    trip_id = trip["id"]

    cloud_settings = _make_settings(
        upload_root,
        auto_index_on_upload=False,
        cloudinary_cloud_name="demo-cloud",
        cloudinary_api_key="123456",
        cloudinary_api_secret="super-secret-value",
        cloudinary_folder="triptales",
    )
    trip_svc = TripService(database=fake_db, settings=cloud_settings)  # type: ignore[arg-type]
    cloud_media_svc = MediaService(
        database=fake_db,  # type: ignore[arg-type]
        trip_service=trip_svc,
        settings=cloud_settings,
    )
    memory_client.app.dependency_overrides[get_media_service] = lambda: cloud_media_svc  # type: ignore[attr-defined]

    # 1. Successful Cloudinary upload
    upload_mock = MagicMock(
        return_value=CloudinaryUploadResult(
            secure_url="https://res.cloudinary.com/demo-cloud/image/upload/v1/triptales/sample.jpg",
            public_id="triptales/users/u1/trips/t1/photos/sample",
            resource_type="image",
        )
    )
    delete_mock = MagicMock(return_value=True)
    monkeypatch.setattr("app.services.media.media_service.upload_to_cloudinary", upload_mock)
    monkeypatch.setattr("app.services.media.media_service.delete_from_cloudinary", delete_mock)

    img_bytes = _create_image_bytes("JPEG")
    resp = memory_client.post(
        f"/api/trips/{trip_id}/memories/photos",
        files=[("files", ("sunset.jpg", img_bytes, "image/jpeg"))],
        data={"trip_day_number": "1", "trip_day_date": trip["start_date"], "captions": "Cloud sunset"},
        headers=alice_headers,
    )
    assert resp.status_code == 201
    created = resp.json()[0]
    assert created["storage_provider"] == "cloudinary"
    assert created["cloudinary_url"] == "https://res.cloudinary.com/demo-cloud/image/upload/v1/triptales/sample.jpg"
    assert created["cloudinary_public_id"] == "triptales/users/u1/trips/t1/photos/sample"
    assert created["storage_path"] is None
    assert "super-secret-value" not in str(created)
    assert "123456" not in str(created)
    upload_mock.assert_called_once()

    stored = fake_db["memories"].find_one({"_id": ObjectId(created["id"])})
    assert stored is not None
    assert stored["cloudinary_public_id"] == "triptales/users/u1/trips/t1/photos/sample"

    # 2. Retrieval endpoint serves Cloudinary bytes through backend proxy
    fake_upstream = MagicMock()
    fake_upstream.content = img_bytes
    fake_upstream.headers = {"content-type": "image/jpeg"}
    fake_upstream.raise_for_status = MagicMock()
    monkeypatch.setattr("httpx.get", MagicMock(return_value=fake_upstream))

    get_resp = memory_client.get(
        f"/api/trips/{trip_id}/memories/{created['id']}/media",
        headers=alice_headers,
    )
    assert get_resp.status_code == 200
    assert get_resp.headers["content-type"] == "image/jpeg"
    assert get_resp.content == img_bytes

    # 3. Cloudinary error returns 502 and leaves no incomplete MongoDB record
    before_count = len(fake_db["memories"].docs)
    upload_mock.side_effect = CloudinaryStorageError("Cloud media upload failed (RuntimeError).")
    fail_resp = memory_client.post(
        f"/api/trips/{trip_id}/memories/photos",
        files=[("files", ("fail.jpg", _create_image_bytes("JPEG"), "image/jpeg"))],
        data={"trip_day_number": "1", "trip_day_date": trip["start_date"], "captions": "Should fail"},
        headers=alice_headers,
    )
    assert fail_resp.status_code == 502
    assert len(fake_db["memories"].docs) == before_count

    # 4. Delete photo calls delete_from_cloudinary with stored public_id
    del_resp = memory_client.delete(
        f"/api/trips/{trip_id}/memories/{created['id']}",
        headers=alice_headers,
    )
    assert del_resp.status_code == 204
    delete_mock.assert_called_once_with(
        "triptales/users/u1/trips/t1/photos/sample",
        cloud_settings,
        resource_type="image",
    )


def test_cloudinary_video_upload_retrieve_failure_and_delete(
    memory_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cloudinary video uploads use resource_type='video', preserve metadata/frames, retrieve safely, handle errors, and delete cleanly."""
    from unittest.mock import MagicMock

    from app.services.media.cloudinary_storage import (
        CloudinaryStorageError,
        CloudinaryUploadResult,
    )
    from app.services.media.dependencies import get_media_service
    from app.services.media.media_service import MediaService
    from app.services.trips.trip_service import TripService

    _, alice_headers, trip = _setup_user_and_trip(memory_client, "Alice", "cloudvid@example.com")
    trip_id = trip["id"]

    cloud_settings = _make_settings(
        upload_root,
        auto_index_on_upload=False,
        cloudinary_cloud_name="demo-cloud",
        cloudinary_api_key="123456",
        cloudinary_api_secret="super-secret-video",
        cloudinary_folder="triptales",
    )
    trip_svc = TripService(database=fake_db, settings=cloud_settings)  # type: ignore[arg-type]
    cloud_media_svc = MediaService(
        database=fake_db,  # type: ignore[arg-type]
        trip_service=trip_svc,
        settings=cloud_settings,
    )
    memory_client.app.dependency_overrides[get_media_service] = lambda: cloud_media_svc  # type: ignore[attr-defined]

    upload_mock = MagicMock(
        return_value=CloudinaryUploadResult(
            secure_url="https://res.cloudinary.com/demo-cloud/video/upload/v1/triptales/clip.mp4",
            public_id="triptales/users/u1/trips/t1/videos/clip",
            resource_type="video",
        )
    )
    delete_mock = MagicMock(return_value=True)
    monkeypatch.setattr("app.services.media.media_service.upload_to_cloudinary", upload_mock)
    monkeypatch.setattr("app.services.media.media_service.delete_from_cloudinary", delete_mock)

    video_bytes = _create_mp4_bytes(tmp_path)
    resp = memory_client.post(
        f"/api/trips/{trip_id}/memories/videos",
        files={"file": ("beach_waves.mp4", video_bytes, "video/mp4")},
        data={"trip_day_number": "1", "trip_day_date": trip["start_date"], "caption": "Waves clip"},
        headers=alice_headers,
    )
    assert resp.status_code == 201
    created = resp.json()
    assert created["storage_provider"] == "cloudinary"
    assert created["cloudinary_url"] == "https://res.cloudinary.com/demo-cloud/video/upload/v1/triptales/clip.mp4"
    assert created["cloudinary_public_id"] == "triptales/users/u1/trips/t1/videos/clip"
    assert created["storage_path"] is None
    assert created["metadata"]["width"] > 0
    assert len(created["metadata"]["frames"]) > 0
    assert "super-secret-video" not in str(created)
    assert "123456" not in str(created)
    assert upload_mock.call_args.kwargs["resource_type"] == "video"

    # Retrieval serves Cloudinary video bytes through authenticated backend proxy
    fake_upstream = MagicMock()
    fake_upstream.content = video_bytes
    fake_upstream.headers = {"content-type": "video/mp4"}
    fake_upstream.raise_for_status = MagicMock()
    monkeypatch.setattr("httpx.get", MagicMock(return_value=fake_upstream))

    get_resp = memory_client.get(
        f"/api/trips/{trip_id}/memories/{created['id']}/media",
        headers=alice_headers,
    )
    assert get_resp.status_code == 200
    assert get_resp.headers["content-type"] == "video/mp4"
    assert get_resp.content == video_bytes

    # Cloudinary error returns 502 and leaves no incomplete MongoDB record
    before_count = len(fake_db["memories"].docs)
    upload_mock.side_effect = CloudinaryStorageError("Cloud media upload failed (RuntimeError).")
    fail_resp = memory_client.post(
        f"/api/trips/{trip_id}/memories/videos",
        files={"file": ("fail.mp4", video_bytes, "video/mp4")},
        data={"trip_day_number": "1", "trip_day_date": trip["start_date"], "caption": "Should fail"},
        headers=alice_headers,
    )
    assert fail_resp.status_code == 502
    assert len(fake_db["memories"].docs) == before_count

    # Delete calls delete_from_cloudinary with resource_type='video'
    del_resp = memory_client.delete(
        f"/api/trips/{trip_id}/memories/{created['id']}",
        headers=alice_headers,
    )
    assert del_resp.status_code == 204
    delete_mock.assert_called_once_with(
        "triptales/users/u1/trips/t1/videos/clip",
        cloud_settings,
        resource_type="video",
    )








