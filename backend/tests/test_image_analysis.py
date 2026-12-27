"""Unit and integration tests for Module 3: AI-Based Image Understanding (mocked)."""

import json
from collections.abc import Generator
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from groq import APIConnectionError, APITimeoutError
from PIL import Image
from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.image_analysis import IMAGE_ANALYSES_COLLECTION, AnalysisStatus
from app.models.memory import MEMORIES_COLLECTION
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.computer_vision.analysis_repository import (
    IMAGE_ANALYSES_MEMORY_UNIQUE_INDEX_NAME,
    ensure_image_analysis_indexes,
)
from main import create_app

TEST_JWT_SECRET = "unit-test-vision-jwt-secret-key-do-not-use-in-prod"


class FakeInsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, keys: list[tuple[str, int]]) -> "FakeCursor":
        for field, direction in reversed(keys):
            self._docs.sort(key=lambda d: d[field], reverse=(direction < 0))
        return self

    def __iter__(self) -> Generator[dict[str, Any], None, None]:
        for doc in self._docs:
            yield dict(doc)


class FakeCollection:
    def __init__(self, unique_field: str | None = None) -> None:
        self.docs: dict[ObjectId, dict[str, Any]] = {}
        self.indexes: list[tuple[list[tuple[str, int]], dict[str, Any]]] = []
        self._unique_field = unique_field

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        self.indexes.append((keys, kwargs))
        return kwargs.get("name", "index")

    def insert_one(self, document: dict[str, Any]) -> FakeInsertOneResult:
        if self._unique_field:
            val = document.get(self._unique_field)
            if any(doc.get(self._unique_field) == val for doc in self.docs.values()):
                raise DuplicateKeyError(f"duplicate {self._unique_field}")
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
        return_document: ReturnDocument = ReturnDocument.AFTER,
    ) -> dict[str, Any] | None:
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                before = dict(doc)
                if "$set" in update:
                    doc.update(update["$set"])
                if "$inc" in update:
                    for field, delta in update["$inc"].items():
                        doc[field] = doc.get(field, 0) + delta
                self.docs[oid] = doc
                return dict(doc) if return_document == ReturnDocument.AFTER else before
        return None


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {
            USERS_COLLECTION: FakeCollection(unique_field="email"),
            TRIPS_COLLECTION: FakeCollection(),
            MEMORIES_COLLECTION: FakeCollection(),
            IMAGE_ANALYSES_COLLECTION: FakeCollection(unique_field="memory_id"),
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
        "groq_api_key": "gsk_test_mock_key_12345",
        "groq_vision_model": "qwen/qwen3.8-27b",
        "groq_timeout_seconds": 15.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_png_bytes() -> bytes:
    img = Image.new("RGB", (32, 24), color=(180, 60, 40))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _valid_vision_json() -> str:
    return json.dumps(
        {
            "scene_description": "A red shrine gate standing along a wooded mountain path.",
            "caption": "Quiet morning walk along a shaded shrine trail.",
            "objects_detected": ["wooden gate", "stone lantern"],
            "buildings_and_landmarks": ["Shinto torii gate"],
            "natural_elements": ["pine trees", "overcast sky"],
            "activities": ["walking", "sightseeing"],
            "possible_location": None,
            "location_evidence": None,
            "confidence": "medium",
            "uncertainty_notes": "No visible signage confirms the specific shrine name.",
        }
    )


def _mock_groq_completion(content: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def upload_root(tmp_path: Path) -> Path:
    root = tmp_path / "uploads"
    root.mkdir()
    return root


def _build_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    settings: Settings,
) -> TestClient:
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_database] = lambda: fake_db
    return TestClient(app)


@pytest.fixture
def vision_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> Generator[TestClient, None, None]:
    settings = _make_settings(upload_root)
    with _build_client(monkeypatch, fake_db, settings) as client:
        yield client
    mongodb_manager.close()
    get_settings.cache_clear()


def _create_user_trip_and_photo(
    client: TestClient,
    name: str = "Alice",
    email: str = "alice@example.com",
) -> tuple[dict[str, str], dict[str, Any], dict[str, Any]]:
    assert (
        client.post(
            "/api/auth/register",
            json={"full_name": name, "email": email, "password": "StrongPass!123"},
        ).status_code
        == 201
    )
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPass!123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    trip = client.post(
        "/api/trips",
        json={
            "title": "Kyoto Trip",
            "destination": "Kyoto",
            "start_date": "2026-10-10",
            "end_date": "2026-10-15",
        },
        headers=headers,
    ).json()
    photo = client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("shrine.png", _create_png_bytes(), "image/png"))],
        headers=headers,
    ).json()[0]
    return headers, trip, photo


def _patch_async_groq(
    monkeypatch: pytest.MonkeyPatch,
    side_effect: Any = None,
    return_value: Any = None,
) -> MagicMock:
    mock_instance = MagicMock()
    mock_instance.chat.completions.create = AsyncMock(
        side_effect=side_effect,
        return_value=return_value,
    )
    mock_instance.close = AsyncMock()
    mock_cls = MagicMock(return_value=mock_instance)
    monkeypatch.setattr(
        "app.services.computer_vision.groq_vision_client.AsyncGroq",
        mock_cls,
    )
    return mock_instance


def test_ensure_image_analysis_indexes_creates_unique_memory_index(
    fake_db: FakeDatabase,
) -> None:
    """ensure_image_analysis_indexes should create a unique index on memory_id."""
    name = ensure_image_analysis_indexes(fake_db)  # type: ignore[arg-type]
    assert name == IMAGE_ANALYSES_MEMORY_UNIQUE_INDEX_NAME
    keys, kwargs = fake_db[IMAGE_ANALYSES_COLLECTION].indexes[0]
    assert keys == [("memory_id", ASCENDING)]
    assert kwargs.get("unique") is True


def test_analyze_photo_success_persists_and_retrieves(
    vision_client: TestClient,
    fake_db: FakeDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /analyze runs Groq Vision, stores structured result, and GET /analysis returns it."""
    headers, trip, photo = _create_user_trip_and_photo(vision_client)
    groq_mock = _patch_async_groq(
        monkeypatch,
        return_value=_mock_groq_completion(_valid_vision_json()),
    )

    resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["memory_id"] == photo["id"]
    assert body["trip_id"] == trip["id"]
    assert body["status"] == "completed"
    assert body["model"] == "qwen/qwen3.8-27b"
    assert body["attempt_count"] == 1
    assert body["analyzed_at"] is not None
    assert body["result"]["scene_description"].startswith("A red shrine gate")
    assert body["result"]["objects_detected"] == ["wooden gate", "stone lantern"]
    assert body["result"]["buildings_and_landmarks"] == ["Shinto torii gate"]
    assert body["result"]["natural_elements"] == ["pine trees", "overcast sky"]
    assert body["result"]["activities"] == ["walking", "sightseeing"]
    assert body["result"]["possible_location"] is None
    assert body["result"]["confidence"] == "medium"
    assert "uncertainty_notes" in body["result"]

    # Verify Groq SDK was called with data URL and json_object format, and closed
    groq_mock.chat.completions.create.assert_awaited_once()
    call_kwargs = groq_mock.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "qwen/qwen3.8-27b"
    assert call_kwargs["response_format"] == {"type": "json_object"}
    content_parts = call_kwargs["messages"][0]["content"]
    assert content_parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    groq_mock.close.assert_awaited_once()

    # Original memory metadata was not overwritten
    mem_doc = fake_db[MEMORIES_COLLECTION].find_one({"_id": ObjectId(photo["id"])})
    assert mem_doc is not None
    assert mem_doc["metadata"]["format"] == "PNG"

    # GET /api/memories/{memory_id}/analysis returns persisted record
    get_resp = vision_client.get(f"/api/memories/{photo['id']}/analysis", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json() == body


def test_duplicate_processing_blocked_with_409(
    vision_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Calling POST /analyze a second time on a completed memory returns 409 Conflict."""
    headers, _, photo = _create_user_trip_and_photo(vision_client)
    groq_mock = _patch_async_groq(
        monkeypatch,
        return_value=_mock_groq_completion(_valid_vision_json()),
    )

    first = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert first.status_code == 200

    second = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert second.status_code == 409
    assert groq_mock.chat.completions.create.await_count == 1


def test_retry_after_timeout_and_api_failure_preserves_media(
    vision_client: TestClient,
    upload_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Timeout/API failures record failed status, preserve original photo, and allow retry."""
    headers, _, photo = _create_user_trip_and_photo(vision_client)
    photo_file = upload_root / photo["storage_path"]
    assert photo_file.exists()

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    _patch_async_groq(monkeypatch, side_effect=APITimeoutError(request=req))

    timeout_resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert timeout_resp.status_code == 504
    assert photo_file.exists()

    failed_get = vision_client.get(f"/api/memories/{photo['id']}/analysis", headers=headers)
    assert failed_get.status_code == 200
    assert failed_get.json()["status"] == AnalysisStatus.FAILED.value
    assert failed_get.json()["attempt_count"] == 1

    # Retry succeeds and increments attempt_count to 2
    _patch_async_groq(
        monkeypatch,
        return_value=_mock_groq_completion(_valid_vision_json()),
    )
    retry_resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert retry_resp.status_code == 200
    assert retry_resp.json()["status"] == "completed"
    assert retry_resp.json()["attempt_count"] == 2
    assert photo_file.exists()


def test_groq_connection_error_and_invalid_json_responses(
    vision_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Provider connection errors and malformed AI JSON return 502 and mark analysis failed."""
    headers, _, photo = _create_user_trip_and_photo(vision_client)

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    _patch_async_groq(monkeypatch, side_effect=APIConnectionError(request=req))
    conn_resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert conn_resp.status_code == 502

    _patch_async_groq(monkeypatch, return_value=_mock_groq_completion("not-valid-json"))
    bad_json_resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert bad_json_resp.status_code == 502

    # Missing required schema fields
    _patch_async_groq(
        monkeypatch,
        return_value=_mock_groq_completion(json.dumps({"caption": "Only caption"})),
    )
    incomplete_resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert incomplete_resp.status_code == 502
    assert (
        vision_client.get(f"/api/memories/{photo['id']}/analysis", headers=headers)
        .json()["attempt_count"]
        == 3
    )


def test_ownership_auth_and_not_found_checks(
    vision_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Endpoints enforce JWT auth (401), trip ownership (403), invalid ID (400), and missing (404)."""
    alice_headers, _, photo = _create_user_trip_and_photo(
        vision_client, "Alice", "alice@example.com"
    )
    bob_headers, _, _ = _create_user_trip_and_photo(vision_client, "Bob", "bob@example.com")

    # Unauthenticated -> 401
    assert vision_client.post(f"/api/memories/{photo['id']}/analyze").status_code == 401
    assert vision_client.get(f"/api/memories/{photo['id']}/analysis").status_code == 401

    # Bob cannot analyze or view Alice's photo -> 403
    assert (
        vision_client.post(
            f"/api/memories/{photo['id']}/analyze", headers=bob_headers
        ).status_code
        == 403
    )
    assert (
        vision_client.get(
            f"/api/memories/{photo['id']}/analysis", headers=bob_headers
        ).status_code
        == 403
    )

    # Invalid ID -> 400; missing ID -> 404
    assert (
        vision_client.post("/api/memories/not-an-id/analyze", headers=alice_headers).status_code
        == 400
    )
    assert (
        vision_client.get("/api/memories/not-an-id/analysis", headers=alice_headers).status_code
        == 400
    )
    assert (
        vision_client.post(f"/api/memories/{ObjectId()}/analyze", headers=alice_headers).status_code
        == 404
    )
    assert (
        vision_client.get(f"/api/memories/{ObjectId()}/analysis", headers=alice_headers).status_code
        == 404
    )
    # Photo exists but not yet analyzed -> 404 on GET /analysis
    assert (
        vision_client.get(f"/api/memories/{photo['id']}/analysis", headers=alice_headers).status_code
        == 404
    )


def test_non_photo_memory_and_missing_image_file(
    vision_client: TestClient,
    upload_root: Path,
) -> None:
    """Notes cannot be analyzed (400), and missing image files fail cleanly (404)."""
    headers, trip, photo = _create_user_trip_and_photo(vision_client)

    note = vision_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"content": "Just a text note"},
        headers=headers,
    ).json()

    assert (
        vision_client.post(f"/api/memories/{note['id']}/analyze", headers=headers).status_code
        == 400
    )
    assert (
        vision_client.get(f"/api/memories/{note['id']}/analysis", headers=headers).status_code
        == 400
    )

    # Delete photo file from disk to simulate missing/unreadable media
    (upload_root / photo["storage_path"]).unlink()
    missing_file = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert missing_file.status_code == 404


def test_missing_groq_key_and_unsupported_vision_model(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """Missing GROQ_API_KEY returns 503; non-vision model returns 400 without switching."""
    no_key_settings = _make_settings(upload_root, groq_api_key=None)
    with _build_client(monkeypatch, fake_db, no_key_settings) as client:
        headers, _, photo = _create_user_trip_and_photo(client)
        resp = client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
        assert resp.status_code == 503
        assert "Groq API key" in resp.json()["detail"]
    mongodb_manager.close()
    get_settings.cache_clear()

    bad_model_settings = _make_settings(
        upload_root,
        groq_vision_model="llama-3.3-70b-versatile",
    )
    with _build_client(monkeypatch, fake_db, bad_model_settings) as client:
        headers, _, photo = _create_user_trip_and_photo(
            client, "Bob", "bob@example.com"
        )
        resp = client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
        assert resp.status_code == 400
        assert "does not support image inputs" in resp.json()["detail"]
    mongodb_manager.close()
    get_settings.cache_clear()


def test_database_error_during_analysis_persistence(
    vision_client: TestClient,
    fake_db: FakeDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Database failure when persisting analysis returns 500 without touching media."""
    headers, _, photo = _create_user_trip_and_photo(vision_client)
    _patch_async_groq(
        monkeypatch,
        return_value=_mock_groq_completion(_valid_vision_json()),
    )

    with patch.object(
        fake_db[IMAGE_ANALYSES_COLLECTION],
        "insert_one",
        side_effect=PyMongoError("write failed"),
    ):
        resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
        assert resp.status_code == 500


def test_lifespan_ensures_image_analysis_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """FastAPI lifespan should ensure image_analyses unique memory_id index on startup."""
    settings = _make_settings(upload_root, mongodb_uri="mongodb+srv://mock:mock@cluster.local/")
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)

    with (
        patch.object(mongodb_manager, "connect", MagicMock(return_value=True)),
        patch.object(mongodb_manager, "get_database", MagicMock(return_value=fake_db)),
        patch.object(mongodb_manager, "close"),
        patch("main.ensure_organization_indexes"),
        patch("main.ensure_highlight_indexes"),
        patch("main.ensure_location_indexes"),
        patch("main.ensure_story_indexes"),
        patch("main.ensure_journal_indexes"),
        patch("main.ensure_embedding_indexes"),
    ):
        app = create_app()
        with TestClient(app):
            keys, kwargs = fake_db[IMAGE_ANALYSES_COLLECTION].indexes[0]
            assert keys == [("memory_id", ASCENDING)]
            assert kwargs.get("unique") is True

    get_settings.cache_clear()


def test_default_groq_vision_model_is_qwen38_and_supported() -> None:
    """Default GROQ_VISION_MODEL should be qwen/qwen3.8-27b and validated as supported."""
    from app.services.computer_vision.groq_vision_client import SUPPORTED_GROQ_VISION_MODELS

    default_settings = Settings(_env_file=None)
    assert default_settings.groq_vision_model == "qwen/qwen3.8-27b"
    assert "qwen/qwen3.8-27b" in SUPPORTED_GROQ_VISION_MODELS


def test_analyze_cloudinary_photo_downloads_and_persists_analysis(
    vision_client: TestClient,
    fake_db: FakeDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Photos stored on Cloudinary (storage_path=None, cloudinary_url set) should analyze cleanly."""
    headers, _, photo = _create_user_trip_and_photo(vision_client)
    cloud_url = "https://res.cloudinary.com/demo/image/upload/v1/triptales/sample.jpg"
    fake_db[MEMORIES_COLLECTION].docs[ObjectId(photo["id"])].update(
        {
            "storage_path": None,
            "storage_provider": "cloudinary",
            "cloudinary_url": cloud_url,
            "cloudinary_public_id": "triptales/sample",
        }
    )

    buf = BytesIO()
    Image.new("RGB", (32, 32), color=(100, 150, 200)).save(buf, format="JPEG")
    jpeg_bytes = buf.getvalue()
    mock_http_response = MagicMock()
    mock_http_response.content = jpeg_bytes
    mock_http_response.headers = {"content-type": "image/jpeg"}
    mock_http_response.raise_for_status = MagicMock()

    mock_http_client = MagicMock()
    mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
    mock_http_client.__aexit__ = AsyncMock(return_value=False)
    mock_http_client.get = AsyncMock(return_value=mock_http_response)

    monkeypatch.setattr(
        "app.services.computer_vision.groq_vision_client.httpx.AsyncClient",
        MagicMock(return_value=mock_http_client),
    )
    mock_create = _patch_async_groq(
        monkeypatch,
        return_value=_mock_groq_completion(_valid_vision_json()),
    )

    resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["result"]["caption"]
    assert body["result"]["scene_description"]
    mock_http_client.get.assert_awaited_once_with(cloud_url)
    mock_create.chat.completions.create.assert_awaited_once()


def test_analyze_cloudinary_photo_fetch_error_returns_502(
    vision_client: TestClient,
    fake_db: FakeDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If downloading a Cloudinary photo fails, return 502 and mark analysis failed."""
    headers, _, photo = _create_user_trip_and_photo(vision_client)
    fake_db[MEMORIES_COLLECTION].docs[ObjectId(photo["id"])].update(
        {
            "storage_path": None,
            "storage_provider": "cloudinary",
            "cloudinary_url": "https://res.cloudinary.com/demo/image/upload/v1/triptales/missing.jpg",
        }
    )

    mock_http_client = MagicMock()
    mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
    mock_http_client.__aexit__ = AsyncMock(return_value=False)
    mock_http_client.get = AsyncMock(
        side_effect=httpx.ConnectError("network error")
    )

    monkeypatch.setattr(
        "app.services.computer_vision.groq_vision_client.httpx.AsyncClient",
        MagicMock(return_value=mock_http_client),
    )

    resp = vision_client.post(f"/api/memories/{photo['id']}/analyze", headers=headers)
    assert resp.status_code == 502
    assert "cloud storage" in resp.json()["detail"].lower()
    persisted_resp = vision_client.get(f"/api/memories/{photo['id']}/analysis", headers=headers)
    assert persisted_resp.status_code == 200
    assert persisted_resp.json()["status"] == AnalysisStatus.FAILED.value
