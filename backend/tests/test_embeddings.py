"""Unit and integration tests for HuggingFace Sentence Transformers and FAISS Vector Search."""

from collections.abc import Generator
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from PIL import ExifTags, Image
from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.embedding import MEMORY_EMBEDDINGS_COLLECTION
from app.models.image_analysis import IMAGE_ANALYSES_COLLECTION, AnalysisStatus
from app.models.location import (
    MEMORY_LOCATIONS_COLLECTION,
    LocationSource,
    VerificationStatus,
)
from app.models.memory import MEMORIES_COLLECTION
from app.models.story import TRAVEL_STORIES_COLLECTION, StoryStyle
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.embeddings.dependencies import (
    get_faiss_vector_store,
    get_text_embedder,
)
from app.services.embeddings.embedder import EmbeddingError, _normalize_vectors
from app.services.embeddings.embedding_repository import (
    MEMORY_EMBEDDINGS_MEMORY_UNIQUE_INDEX_NAME,
    MEMORY_EMBEDDINGS_TRIP_USER_INDEX_NAME,
    MEMORY_EMBEDDINGS_VECTOR_UNIQUE_INDEX_NAME,
    ensure_embedding_indexes,
)
from app.services.embeddings.faiss_store import FaissVectorStore
from app.services.storytelling.dependencies import get_groq_story_client
from app.services.storytelling.groq_story_client import GroqStoryClient
from main import create_app

TEST_JWT_SECRET = "unit-test-embeddings-jwt-secret-key-do-not-use-in-prod"


class FakeInsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, keys: list[tuple[str, int]]) -> "FakeCursor":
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

    def delete_many(self, query: dict[str, Any]) -> Any:
        deleted = 0
        for oid, doc in list(self.docs.items()):
            if all(doc.get(k) == v for k, v in query.items()):
                del self.docs[oid]
                deleted += 1
        return MagicMock(deleted_count=deleted)


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {
            USERS_COLLECTION: FakeCollection(unique_email=True),
            TRIPS_COLLECTION: FakeCollection(),
            MEMORIES_COLLECTION: FakeCollection(),
            IMAGE_ANALYSES_COLLECTION: FakeCollection(),
            MEMORY_LOCATIONS_COLLECTION: FakeCollection(),
            MEMORY_EMBEDDINGS_COLLECTION: FakeCollection(),
            TRAVEL_STORIES_COLLECTION: FakeCollection(),
            "trip_highlights": FakeCollection(),
            "refresh_sessions": FakeCollection(),
        }

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections[name]


class MockTextEmbedder:
    """Deterministic keyword-projection embedder (no model download required)."""

    model_name = "sentence-transformers/all-MiniLM-L6-v2"

    def __init__(self) -> None:
        self.fail = False

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if self.fail:
            raise EmbeddingError("Simulated embedding model failure.")
        vectors: list[np.ndarray] = []
        for text in texts:
            lower = text.lower()
            v = np.array(
                [
                    1.0 if ("temple" in lower or "shrine" in lower or "kyoto" in lower) else 0.05,
                    1.0 if ("tea" in lower or "matcha" in lower or "cafe" in lower) else 0.05,
                    1.0 if ("beach" in lower or "ocean" in lower or "sunset" in lower) else 0.05,
                    1.0 if ("mountain" in lower or "hike" in lower or "trail" in lower) else 0.05,
                ],
                dtype=np.float32,
            )
            vectors.append(v)
        return _normalize_vectors(np.vstack(vectors))


class StubStoryClient(GroqStoryClient):
    def __init__(self) -> None:
        self.captured_contexts: list[dict[str, Any]] = []

    async def generate_story(
        self,
        context_payload: dict[str, Any],
        writing_style: StoryStyle,
        instructions: str | None,
        include_daily_summaries: bool,
        settings: Settings,
    ) -> dict[str, Any]:
        self.captured_contexts.append(context_payload)
        return {
            "title": "Grounded Semantic Story",
            "content": "Narrative using chronological days and semantic context.",
            "daily_summaries": [],
        }


def _make_settings(upload_dir: Path, faiss_dir: Path) -> Settings:
    return Settings(
        _env_file=None,
        mongodb_uri=None,
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=60,
        upload_dir=str(upload_dir),
        faiss_index_dir=str(faiss_dir),
        groq_api_key="gsk_test_embeddings_story_placeholder",
    )


def _create_jpeg_bytes(exif_dt: str = "2026:12:10 10:00:00") -> bytes:
    image = Image.new("RGB", (40, 30), color=(40, 90, 140))
    buf = BytesIO()
    exif = Image.Exif()
    exif[0x0132] = exif_dt
    exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
    exif_ifd[0x9003] = exif_dt
    image.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def mock_embedder() -> MockTextEmbedder:
    return MockTextEmbedder()


@pytest.fixture
def stub_story_client() -> StubStoryClient:
    return StubStoryClient()


@pytest.fixture
def emb_env(tmp_path: Path) -> tuple[Path, Path, FaissVectorStore]:
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    faiss_dir = tmp_path / "faiss_index"
    store = FaissVectorStore(faiss_dir)
    return upload_dir, faiss_dir, store


@pytest.fixture
def emb_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    mock_embedder: MockTextEmbedder,
    stub_story_client: StubStoryClient,
    emb_env: tuple[Path, Path, FaissVectorStore],
) -> Generator[TestClient, None, None]:
    upload_dir, faiss_dir, store = emb_env
    settings = _make_settings(upload_dir, faiss_dir)
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_database] = lambda: fake_db
    app.dependency_overrides[get_text_embedder] = lambda: mock_embedder
    app.dependency_overrides[get_faiss_vector_store] = lambda: store
    app.dependency_overrides[get_groq_story_client] = lambda: stub_story_client
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        mongodb_manager.close()
        get_settings.cache_clear()


def _register_and_create_trip(
    client: TestClient,
    email: str,
    title: str = "Kyoto Trip",
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    reg = client.post(
        "/api/auth/register",
        json={"full_name": email.split("@")[0], "email": email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    trip = client.post(
        "/api/trips",
        json={
            "title": title,
            "destination": "Kyoto",
            "start_date": "2026-12-10",
            "end_date": "2026-12-12",
            "description": "Temples and matcha tea.",
        },
        headers=headers,
    ).json()
    return reg.json(), headers, trip


def test_ensure_embedding_indexes_creates_expected_indexes(fake_db: FakeDatabase) -> None:
    """ensure_embedding_indexes must create unique memory_id, vector_id, and (trip_id, user_id) indexes."""
    names = ensure_embedding_indexes(fake_db)  # type: ignore[arg-type]
    assert names == [
        MEMORY_EMBEDDINGS_MEMORY_UNIQUE_INDEX_NAME,
        MEMORY_EMBEDDINGS_VECTOR_UNIQUE_INDEX_NAME,
        MEMORY_EMBEDDINGS_TRIP_USER_INDEX_NAME,
    ]
    recorded = fake_db[MEMORY_EMBEDDINGS_COLLECTION].indexes
    assert recorded[0][0] == [("memory_id", ASCENDING)]
    assert recorded[0][1]["unique"] is True
    assert recorded[1][0] == [("vector_id", ASCENDING)]
    assert recorded[1][1]["unique"] is True


def test_index_search_topk_skip_empty_delete_and_rebuild(
    emb_client: TestClient,
    fake_db: FakeDatabase,
    emb_env: tuple[Path, Path, FaissVectorStore],
) -> None:
    """Indexes meaningful memories, skips empty photos, searches top-k, deletes, and rebuilds."""
    _, faiss_dir, _ = emb_env
    user, headers, trip = _register_and_create_trip(emb_client, "alice@example.com")

    # Upload 2 photos (one with no title/analysis -> skipped; one with analysis -> indexed)
    up = emb_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("empty.jpg", _create_jpeg_bytes(), "image/jpeg")),
            ("files", ("temple.jpg", _create_jpeg_bytes(), "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    m_empty, m_temple = up.json()

    n1 = emb_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Matcha Break", "content": "Quiet green tea house by the river."},
        headers=headers,
    ).json()
    n2 = emb_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Coastal Sunset", "content": "Walking along the sandy ocean beach."},
        headers=headers,
    ).json()

    now = datetime.now(timezone.utc)
    fake_db[IMAGE_ANALYSES_COLLECTION].insert_one(
        {
            "memory_id": ObjectId(m_temple["id"]),
            "trip_id": ObjectId(trip["id"]),
            "user_id": ObjectId(user["id"]),
            "status": AnalysisStatus.COMPLETED.value,
            "model": "qwen/qwen3.8-27b",
            "attempt_count": 1,
            "result": {
                "scene_description": "Ancient wooden temple gate.",
                "caption": "Autumn temple gate in Kyoto.",
                "objects_detected": ["gate"],
                "buildings_and_landmarks": ["Temple Gate"],
                "natural_elements": ["maple trees"],
                "activities": ["sightseeing"],
                "confidence": "high",
            },
            "error_message": None,
            "analyzed_at": now,
            "created_at": now,
            "updated_at": now,
        }
    )
    fake_db[MEMORY_LOCATIONS_COLLECTION].insert_one(
        {
            "memory_id": ObjectId(m_temple["id"]),
            "trip_id": ObjectId(trip["id"]),
            "user_id": ObjectId(user["id"]),
            "latitude": 35.0,
            "longitude": 135.7,
            "altitude": None,
            "location_name": "Kiyomizu",
            "location_source": LocationSource.MANUAL.value,
            "verification_status": VerificationStatus.USER_CONFIRMED.value,
            "created_at": now,
            "updated_at": now,
        }
    )

    idx_resp = emb_client.post(f"/api/trips/{trip['id']}/embeddings/index", headers=headers)
    assert idx_resp.status_code == 200
    idx_data = idx_resp.json()
    assert idx_data["indexed_count"] == 3
    assert idx_data["skipped_count"] == 1
    assert idx_data["total_vectors"] == 3

    # Verify FAISS index persisted on disk and reloads cleanly
    assert (faiss_dir / "memories.faiss").exists()
    reloaded_store = FaissVectorStore(faiss_dir)
    assert reloaded_store.total_vectors == 3

    # Semantic search top-k
    search_resp = emb_client.post(
        f"/api/trips/{trip['id']}/embeddings/search",
        json={"query": "ancient temple in Kyoto", "top_k": 2},
        headers=headers,
    )
    assert search_resp.status_code == 200
    hits = search_resp.json()["results"]
    assert len(hits) == 2
    assert hits[0]["memory_id"] == m_temple["id"]
    assert hits[0]["caption"] == "Autumn temple gate in Kyoto."
    assert hits[0]["location_name"] == "Kiyomizu"
    assert hits[0]["thumbnail_url"] == f"/api/trips/{trip['id']}/memories/{m_temple['id']}/media"

    # Delete one embedding and verify rebuild synchronizes
    del_resp = emb_client.delete(
        f"/api/trips/{trip['id']}/embeddings/{n2['id']}",
        headers=headers,
    )
    assert del_resp.status_code == 204

    status_resp = emb_client.get(f"/api/trips/{trip['id']}/embeddings/status", headers=headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["indexed_memories"] == 2
    assert status_resp.json()["synchronized"] is True

    rebuild_resp = emb_client.post(f"/api/trips/{trip['id']}/embeddings/rebuild", headers=headers)
    assert rebuild_resp.status_code == 200
    assert rebuild_resp.json()["total_vectors"] == 3

    # Remove n2 from memories and verify rebuild cleans up the stale embedding
    fake_db[MEMORIES_COLLECTION].delete_one({"_id": ObjectId(n2["id"])})
    rebuild_after_mem_del = emb_client.post(
        f"/api/trips/{trip['id']}/embeddings/rebuild",
        headers=headers,
    )
    assert rebuild_after_mem_del.status_code == 200
    assert rebuild_after_mem_del.json()["removed_count"] == 1
    assert rebuild_after_mem_del.json()["total_vectors"] == 2


def test_user_and_trip_isolation_auth_validation_and_story_integration(
    emb_client: TestClient,
    mock_embedder: MockTextEmbedder,
    stub_story_client: StubStoryClient,
) -> None:
    """Prevents cross-user/cross-trip leakage, enforces auth/validation, and enriches stories."""
    _, alice_headers, alice_trip1 = _register_and_create_trip(emb_client, "alice@example.com", "Alice Kyoto")
    alice_trip2 = emb_client.post(
        "/api/trips",
        json={
            "title": "Alice Alps",
            "destination": "Alps",
            "start_date": "2026-12-15",
            "end_date": "2026-12-16",
        },
        headers=alice_headers,
    ).json()
    _, bob_headers, bob_trip = _register_and_create_trip(emb_client, "bob@example.com", "Bob Kyoto")

    emb_client.post(
        f"/api/trips/{alice_trip1['id']}/memories/notes",
        json={"title": "Secret Temple", "content": "Alice's private Kyoto temple note."},
        headers=alice_headers,
    )
    emb_client.post(
        f"/api/trips/{alice_trip2['id']}/memories/notes",
        json={"title": "Alpine Hike", "content": "Mountain trail hike in the Alps."},
        headers=alice_headers,
    )
    emb_client.post(
        f"/api/trips/{bob_trip['id']}/memories/notes",
        json={"title": "Bob Temple", "content": "Bob's Kyoto shrine visit."},
        headers=bob_headers,
    )

    emb_client.post(f"/api/trips/{alice_trip1['id']}/embeddings/index", headers=alice_headers)
    emb_client.post(f"/api/trips/{alice_trip2['id']}/embeddings/index", headers=alice_headers)
    emb_client.post(f"/api/trips/{bob_trip['id']}/embeddings/index", headers=bob_headers)

    # Bob cannot search Alice's trip (403) and Bob's own search never returns Alice's notes
    assert (
        emb_client.post(
            f"/api/trips/{alice_trip1['id']}/embeddings/search",
            json={"query": "temple", "top_k": 5},
            headers=bob_headers,
        ).status_code
        == 403
    )
    bob_search = emb_client.post(
        f"/api/trips/{bob_trip['id']}/embeddings/search",
        json={"query": "temple", "top_k": 5},
        headers=bob_headers,
    ).json()
    assert bob_search["total_results"] == 1
    assert "Bob" in bob_search["results"][0]["matched_text"]

    # Alice searching trip1 does not return trip2's Alps note
    alice_search = emb_client.post(
        f"/api/trips/{alice_trip1['id']}/embeddings/search",
        json={"query": "mountain hike", "top_k": 5},
        headers=alice_headers,
    ).json()
    assert all("Alps" not in r["matched_text"] for r in alice_search["results"])

    # Auth -> 401, blank query -> 422
    assert emb_client.get(f"/api/trips/{alice_trip1['id']}/embeddings/status").status_code == 401
    assert (
        emb_client.post(
            f"/api/trips/{alice_trip1['id']}/embeddings/search",
            json={"query": "   ", "top_k": 5},
            headers=alice_headers,
        ).status_code
        == 422
    )

    # Storytelling integration includes semantic_retrieval_context from Alice's trip1
    story_resp = emb_client.post(
        f"/api/trips/{alice_trip1['id']}/stories/generate",
        json={"writing_style": StoryStyle.SIMPLE_PERSONAL_DIARY.value},
        headers=alice_headers,
    )
    assert story_resp.status_code == 201
    ctx = stub_story_client.captured_contexts[-1]
    assert "semantic_retrieval_context" in ctx
    assert len(ctx["semantic_retrieval_context"]) == 1

    # Embedder failure handled gracefully: 503 on /search, but story generation still succeeds!
    mock_embedder.fail = True
    assert (
        emb_client.post(
            f"/api/trips/{alice_trip1['id']}/embeddings/search",
            json={"query": "temple", "top_k": 5},
            headers=alice_headers,
        ).status_code
        == 503
    )
    fallback_story = emb_client.post(
        f"/api/trips/{alice_trip1['id']}/stories/generate",
        json={"writing_style": StoryStyle.SIMPLE_PERSONAL_DIARY.value},
        headers=alice_headers,
    )
    assert fallback_story.status_code == 201


def test_trip_deletion_removes_trip_vectors_from_faiss_and_mongodb(
    emb_client: TestClient,
    fake_db: FakeDatabase,
    emb_env: tuple[Path, Path, FaissVectorStore],
) -> None:
    """Deleting a trip must remove its vectors from FAISS without affecting other trips."""
    _, faiss_dir, store = emb_env
    _, alice_headers, alice_trip = _register_and_create_trip(emb_client, "alice@example.com", "Alice Trip")
    _, bob_headers, bob_trip = _register_and_create_trip(emb_client, "bob@example.com", "Bob Trip")

    emb_client.post(
        f"/api/trips/{alice_trip['id']}/memories/notes",
        json={"title": "Temple", "content": "Kyoto temple visit."},
        headers=alice_headers,
    )
    emb_client.post(
        f"/api/trips/{bob_trip['id']}/memories/notes",
        json={"title": "Beach", "content": "Sunny ocean beach."},
        headers=bob_headers,
    )

    assert emb_client.post(f"/api/trips/{alice_trip['id']}/embeddings/index", headers=alice_headers).status_code == 200
    assert emb_client.post(f"/api/trips/{bob_trip['id']}/embeddings/index", headers=bob_headers).status_code == 200
    assert store.total_vectors == 2

    del_trip = emb_client.delete(f"/api/trips/{alice_trip['id']}", headers=alice_headers)
    assert del_trip.status_code == 204

    assert store.total_vectors == 1
    assert len(list(fake_db[MEMORY_EMBEDDINGS_COLLECTION].find({"trip_id": ObjectId(alice_trip["id"])}))) == 0
    reloaded = FaissVectorStore(faiss_dir)
    assert reloaded.total_vectors == 1


def test_caption_indexing_gibberish_filtering_and_diagnostic_statuses(
    emb_client: TestClient,
    fake_db: FakeDatabase,
    emb_env: tuple[Path, Path, FaissVectorStore],
) -> None:
    """User captions are embedded, gibberish notes are skipped, and diagnostic statuses distinguish missing vs no-match."""
    _, faiss_dir, store = emb_env
    _, headers, trip = _register_and_create_trip(emb_client, "diag@example.com", "Diag Trip")

    # Empty trip -> diagnostic_status == "no_memories"
    empty_sr = emb_client.post(
        f"/api/trips/{trip['id']}/embeddings/search",
        json={"query": "waterfall", "top_k": 5},
        headers=headers,
    )
    assert empty_sr.status_code == 200
    assert empty_sr.json()["diagnostic_status"] == "no_memories"

    # Upload a photo with caption and add a gibberish note
    img_buf = BytesIO()
    Image.new("RGB", (64, 64), (30, 90, 140)).save(img_buf, format="JPEG")
    up = emb_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[("files", ("img_999.jpg", img_buf.getvalue(), "image/jpeg"))],
        data={"trip_day_number": "1", "trip_day_date": "2026-12-10", "captions": "Waterfall in the green forest"},
        headers=headers,
    )
    assert up.status_code == 201
    photo = up.json()[0]

    emb_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "", "content": ",rlgrgmrgmgmr"},
        headers=headers,
    )

    # Search before indexing -> diagnostic_status == "missing_embeddings" (NOT ok/no_relevant_results!)
    missing_sr = emb_client.post(
        f"/api/trips/{trip['id']}/embeddings/search",
        json={"query": "waterfall", "top_k": 5},
        headers=headers,
    )
    assert missing_sr.status_code == 200
    assert missing_sr.json()["diagnostic_status"] == "missing_embeddings"
    assert missing_sr.json()["total_memories"] == 2

    # Index -> photo caption is indexed, gibberish note is skipped!
    idx_resp = emb_client.post(
        f"/api/trips/{trip['id']}/embeddings/index",
        headers=headers,
    )
    assert idx_resp.status_code == 200
    assert idx_resp.json()["indexed_count"] == 1
    assert idx_resp.json()["skipped_count"] == 1
    assert store.has_vector(1)

    # Search finds the photo with user caption & trip day metadata
    hit_sr = emb_client.post(
        f"/api/trips/{trip['id']}/embeddings/search",
        json={"query": "Waterfall in the green forest", "top_k": 5},
        headers=headers,
    )
    assert hit_sr.status_code == 200
    body = hit_sr.json()
    assert body["diagnostic_status"] == "ok"
    assert body["total_results"] == 1
    assert body["results"][0]["memory_id"] == photo["id"]
    assert body["results"][0]["caption"] == "Waterfall in the green forest"
    assert body["results"][0]["trip_day_number"] == 1

    # Reload FAISS from disk and ensure next vector ID stays safe
    reloaded = FaissVectorStore(faiss_dir)
    assert reloaded.count_for_trip(
        user_id=photo["user_id"], trip_id=trip["id"]
    ) == 1
    reloaded.ensure_next_vector_id(50)
    assert reloaded.allocate_vector_id() == 50

