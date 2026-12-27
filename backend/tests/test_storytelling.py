"""Unit and integration tests for Module 7: Generative AI Travel Storytelling."""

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
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.highlight import (
    TRIP_HIGHLIGHTS_COLLECTION,
    RecommendationStatus,
    UserSelectionStatus,
)
from app.models.image_analysis import IMAGE_ANALYSES_COLLECTION, AnalysisStatus
from app.models.location import (
    MEMORY_LOCATIONS_COLLECTION,
    LocationSource,
    VerificationStatus,
)
from app.models.memory import MEMORIES_COLLECTION
from app.models.story import TRAVEL_STORIES_COLLECTION, StoryStatus, StoryStyle
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.storytelling.dependencies import get_groq_story_client
from app.services.storytelling.groq_story_client import (
    GroqStoryClient,
    StoryProviderError,
    StoryRateLimitError,
    StoryTimeoutError,
)
from app.services.storytelling.story_repository import (
    TRAVEL_STORIES_GROUP_VERSION_INDEX_NAME,
    TRAVEL_STORIES_TRIP_USER_CREATED_INDEX_NAME,
    TRAVEL_STORIES_TRIP_USER_SELECTED_INDEX_NAME,
    ensure_story_indexes,
)
from main import create_app

TEST_JWT_SECRET = "unit-test-story-jwt-secret-key-do-not-use-in-prod"
TEST_GROQ_KEY = "gsk_test_storytelling_secret_key_placeholder"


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

    def update_one(self, query: dict[str, Any], update: dict[str, Any]) -> Any:
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                updated = dict(doc)
                updated.update(update.get("$set", {}))
                self.docs[oid] = updated
                return MagicMock(modified_count=1)
        return MagicMock(modified_count=0)

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        upsert: bool = False,
        return_document: Any = None,
    ) -> dict[str, Any] | None:
        for oid, doc in self.docs.items():
            if all(doc.get(k) == v for k, v in query.items()):
                if "$set" in update:
                    doc.update(update["$set"])
                return dict(doc)
        if upsert:
            oid = ObjectId()
            stored: dict[str, Any] = dict(query)
            if "$setOnInsert" in update:
                stored.update(update["$setOnInsert"])
            if "$set" in update:
                stored.update(update["$set"])
            stored["_id"] = oid
            self.docs[oid] = stored
            return dict(stored)
        return None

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
            MEMORY_LOCATIONS_COLLECTION: FakeCollection(),
            TRAVEL_STORIES_COLLECTION: FakeCollection(),
            "trip_organizations": FakeCollection(),
            "refresh_sessions": FakeCollection(),
            "social_posts": FakeCollection(),
        }

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections[name]


class StubGroqStoryClient(GroqStoryClient):
    """Deterministic stub recording prompts without calling external Groq APIs."""

    def __init__(self) -> None:
        self.story_calls: list[dict[str, Any]] = []
        self.daily_calls: list[dict[str, Any]] = []
        self.caption_calls: list[dict[str, Any]] = []
        self.creative_calls: list[dict[str, Any]] = []
        self.raise_error: Exception | None = None

    async def generate_story(
        self,
        context_payload: dict[str, Any],
        writing_style: StoryStyle,
        instructions: str | None,
        include_daily_summaries: bool,
        settings: Settings,
    ) -> dict[str, Any]:
        if self.raise_error is not None:
            raise self.raise_error
        self.story_calls.append(
            {
                "context": context_payload,
                "style": writing_style,
                "instructions": instructions,
                "include_daily_summaries": include_daily_summaries,
            }
        )
        days = context_payload.get("chronological_days", [])
        summaries = [
            {
                "day_number": d["day_number"],
                "travel_date": d["travel_date"],
                "summary": f"Day {d['day_number']} ({writing_style.value}) summary.",
                "source_memory_ids": [m["verified_facts"]["memory_id"] for m in d["memories"]],
            }
            for d in days
        ]
        return {
            "title": f"{context_payload['trip']['title']} ({writing_style.value})",
            "content": f"Grounded narrative in {writing_style.value} style.",
            "daily_summaries": summaries if include_daily_summaries else [],
        }

    async def generate_creative_kit(
        self,
        context_payload: dict[str, Any],
        writing_style: StoryStyle,
        post_length: str,
        instructions: str | None,
        settings: Settings,
    ) -> dict[str, Any]:
        if self.raise_error is not None:
            raise self.raise_error
        self.creative_calls.append({"style": writing_style, "post_length": post_length})
        dest = context_payload["trip"]["destination"]
        return {
            "creative_titles": [f"Whispers of {dest}", f"Sunrise Over {dest}"],
            "instagram_posts": [{"tone": writing_style.value, "text": f"Morning in {dest}."}],
            "facebook_posts": [{"tone": writing_style.value, "text": f"Highlights from {dest}."}],
            "short_captions": [f"Golden hour in {dest}."],
            "hashtags": ["#TripTales", "#TravelMemories"],
            "quotes": [{"theme": "emotional_nostalgic", "text": f"{dest} stays with you."}],
            "closing_messages": [f"Until next time, {dest}."],
        }

    async def generate_daily_summaries(
        self,
        context_payload: dict[str, Any],
        writing_style: StoryStyle,
        instructions: str | None,
        settings: Settings,
        previous_summaries: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        if self.raise_error is not None:
            raise self.raise_error
        self.daily_calls.append(
            {
                "context": context_payload,
                "style": writing_style,
                "previous_summaries": previous_summaries,
            }
        )
        return [
            {
                "day_number": d["day_number"],
                "travel_date": d["travel_date"],
                "summary": f"Standalone summary for day {d['day_number']}.",
                "source_memory_ids": [m["verified_facts"]["memory_id"] for m in d["memories"]],
            }
            for d in context_payload.get("chronological_days", [])
        ]

    async def generate_photo_captions(
        self,
        photo_contexts: list[dict[str, Any]],
        writing_style: StoryStyle,
        instructions: str | None,
        settings: Settings,
    ) -> list[dict[str, Any]]:
        if self.raise_error is not None:
            raise self.raise_error
        self.caption_calls.append({"photos": photo_contexts, "style": writing_style})
        return [
            {
                "memory_id": p["verified_facts"]["memory_id"],
                "caption": f"Grounded {writing_style.value} caption for {p['verified_facts']['memory_id']}.",
            }
            for p in photo_contexts
        ]


def _make_settings(upload_dir: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "mongodb_uri": None,
        "jwt_secret_key": TEST_JWT_SECRET,
        "jwt_algorithm": "HS256",
        "jwt_access_token_expire_minutes": 60,
        "upload_dir": str(upload_dir),
        "groq_api_key": TEST_GROQ_KEY,
        "groq_story_model": "openai/gpt-oss-120b",
        "groq_timeout_seconds": 15.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_jpeg_bytes(
    color: tuple[int, int, int] = (70, 130, 180),
    exif_dt: str | None = "2026:12:10 10:00:00",
) -> bytes:
    image = Image.new("RGB", (40, 30), color=color)
    buf = BytesIO()
    if exif_dt is not None:
        exif = Image.Exif()
        exif[0x0132] = exif_dt
        exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
        exif_ifd[0x9003] = exif_dt
        image.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        image.save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def stub_client() -> StubGroqStoryClient:
    return StubGroqStoryClient()


@pytest.fixture
def upload_root(tmp_path: Path) -> Path:
    root = tmp_path / "uploads"
    root.mkdir()
    return root


@pytest.fixture
def story_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    stub_client: StubGroqStoryClient,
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
    app.dependency_overrides[get_groq_story_client] = lambda: stub_client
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
            "title": "Autumn in Kyoto",
            "destination": "Kyoto, Japan",
            "start_date": "2026-12-10",
            "end_date": "2026-12-12",
            "description": "Temples, gardens, and local tea.",
        },
        headers=headers,
    )
    assert trip_resp.status_code == 201
    return reg.json(), headers, trip_resp.json()


def _seed_rich_trip_memories(
    client: TestClient,
    fake_db: FakeDatabase,
    user: dict[str, Any],
    headers: dict[str, str],
    trip: dict[str, Any],
) -> dict[str, str]:
    p1 = _create_jpeg_bytes((10, 20, 30), exif_dt="2026:12:10 09:00:00")
    p2 = _create_jpeg_bytes((40, 50, 60), exif_dt="2026:12:11 14:00:00")
    p_rejected = _create_jpeg_bytes((80, 90, 100), exif_dt="2026:12:11 16:00:00")

    up = client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("temple.jpg", p1, "image/jpeg")),
            ("files", ("garden.jpg", p2, "image/jpeg")),
            ("files", ("blurry.jpg", p_rejected, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    m1, m2, m_rej = up.json()

    note_resp = client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Tea House Note", "content": "Quiet matcha break by the river."},
        headers=headers,
    )
    assert note_resp.status_code == 201
    note = note_resp.json()

    now = datetime.now(timezone.utc)
    fake_db[IMAGE_ANALYSES_COLLECTION].insert_one(
        {
            "memory_id": ObjectId(m1["id"]),
            "trip_id": ObjectId(trip["id"]),
            "user_id": ObjectId(user["id"]),
            "status": AnalysisStatus.COMPLETED.value,
            "model": "qwen/qwen3.8-27b",
            "attempt_count": 1,
            "result": {
                "scene_description": "Wooden temple gate surrounded by autumn maples.",
                "caption": "Autumn leaves at the temple gate.",
                "objects_detected": ["wooden gate", "maple trees"],
                "buildings_and_landmarks": ["Temple Gate"],
                "natural_elements": ["maple trees"],
                "activities": ["sightseeing"],
                "possible_location": "Kiyomizu Area",
                "confidence": "medium",
            },
            "error_message": None,
            "analyzed_at": now,
            "created_at": now,
            "updated_at": now,
        }
    )

    fake_db[TRIP_HIGHLIGHTS_COLLECTION].insert_one(
        {
            "user_id": ObjectId(user["id"]),
            "trip_id": ObjectId(trip["id"]),
            "memory_id": ObjectId(m1["id"]),
            "day_number": 1,
            "travel_date": "2026-12-10",
            "quality_score": 90.0,
            "scene_importance_score": 85.0,
            "diversity_score": 100.0,
            "metadata_score": 100.0,
            "final_score": 91.25,
            "quality_breakdown": {},
            "reasons": ["Top moment"],
            "recommendation_status": RecommendationStatus.RECOMMENDED.value,
            "user_selection_status": UserSelectionStatus.ACCEPTED.value,
            "replaced_by_memory_id": None,
            "generated_at": now,
            "updated_at": now,
        }
    )
    fake_db[TRIP_HIGHLIGHTS_COLLECTION].insert_one(
        {
            "user_id": ObjectId(user["id"]),
            "trip_id": ObjectId(trip["id"]),
            "memory_id": ObjectId(m_rej["id"]),
            "day_number": 2,
            "travel_date": "2026-12-11",
            "quality_score": 20.0,
            "scene_importance_score": 20.0,
            "diversity_score": 50.0,
            "metadata_score": 50.0,
            "final_score": 30.0,
            "quality_breakdown": {},
            "reasons": [],
            "recommendation_status": RecommendationStatus.CANDIDATE.value,
            "user_selection_status": UserSelectionStatus.REJECTED.value,
            "replaced_by_memory_id": None,
            "generated_at": now,
            "updated_at": now,
        }
    )
    fake_db[MEMORY_LOCATIONS_COLLECTION].insert_one(
        {
            "memory_id": ObjectId(m2["id"]),
            "trip_id": ObjectId(trip["id"]),
            "user_id": ObjectId(user["id"]),
            "latitude": 35.0116,
            "longitude": 135.7681,
            "altitude": None,
            "location_name": "Arashiyama Bamboo Grove",
            "location_source": LocationSource.MANUAL.value,
            "verification_status": VerificationStatus.USER_CONFIRMED.value,
            "created_at": now,
            "updated_at": now,
        }
    )

    return {"m1": m1["id"], "m2": m2["id"], "rejected": m_rej["id"], "note": note["id"]}


def test_ensure_story_indexes_creates_expected_indexes(fake_db: FakeDatabase) -> None:
    """ensure_story_indexes must create trip/user, group/version, and selected indexes."""
    names = ensure_story_indexes(fake_db)  # type: ignore[arg-type]
    assert names == [
        TRAVEL_STORIES_TRIP_USER_CREATED_INDEX_NAME,
        TRAVEL_STORIES_GROUP_VERSION_INDEX_NAME,
        TRAVEL_STORIES_TRIP_USER_SELECTED_INDEX_NAME,
    ]
    recorded = fake_db[TRAVEL_STORIES_COLLECTION].indexes
    assert recorded[0][0] == [("trip_id", ASCENDING), ("user_id", ASCENDING), ("created_at", DESCENDING)]
    assert recorded[1][0] == [("trip_id", ASCENDING), ("story_group_id", ASCENDING), ("version", DESCENDING)]
    assert recorded[2][0] == [("trip_id", ASCENDING), ("user_id", ASCENDING), ("is_selected", ASCENDING)]


def test_generate_story_grounded_chronological_and_respects_highlights(
    story_client: TestClient,
    fake_db: FakeDatabase,
    stub_client: StubGroqStoryClient,
) -> None:
    """Generates grounded story using accepted highlights, excluding rejected memories."""
    user, headers, trip = _register_and_create_trip(story_client)
    ids = _seed_rich_trip_memories(story_client, fake_db, user, headers, trip)

    resp = story_client.post(
        f"/api/trips/{trip['id']}/stories/generate",
        json={
            "writing_style": StoryStyle.CINEMATIC_DESCRIPTIVE.value,
            "instructions": "Focus on calm morning moments.",
            "include_daily_summaries": True,
        },
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["writing_style"] == StoryStyle.CINEMATIC_DESCRIPTIVE.value
    assert data["version"] == 1
    assert data["status"] == StoryStatus.GENERATED.value
    assert data["is_selected"] is False
    assert ids["m1"] in data["source_memory_ids"]
    assert ids["m2"] in data["source_memory_ids"]
    assert ids["note"] in data["source_memory_ids"]
    assert ids["rejected"] not in data["source_memory_ids"]
    assert len(data["daily_summaries"]) >= 2

    # Verify Groq prompt context separated verified facts vs unverified AI suggestions
    recorded_ctx = stub_client.story_calls[0]["context"]
    days = recorded_ctx["chronological_days"]
    assert days[0]["travel_date"] <= days[1]["travel_date"]
    day1_mems = days[0]["memories"]
    assert day1_mems[0]["verified_facts"]["is_accepted_highlight"] is True
    assert any(
        "ai_suggested_location_unverified: Kiyomizu Area" in item
        for item in day1_mems[0]["uncertain_or_missing"]
    )


def test_story_regeneration_manual_edit_versioning_and_selection(
    story_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Regenerates, edits, selects final version, and preserves original versions."""
    user, headers, trip = _register_and_create_trip(story_client)
    _seed_rich_trip_memories(story_client, fake_db, user, headers, trip)

    v1 = story_client.post(
        f"/api/trips/{trip['id']}/stories/generate",
        json={"writing_style": StoryStyle.SIMPLE_PERSONAL_DIARY.value},
        headers=headers,
    ).json()

    v2_resp = story_client.post(
        f"/api/trips/{trip['id']}/stories/{v1['id']}/regenerate",
        json={
            "writing_style": StoryStyle.SOCIAL_MEDIA_SHORT.value,
            "instructions": "Keep it under 3 sentences.",
        },
        headers=headers,
    )
    assert v2_resp.status_code == 201
    v2 = v2_resp.json()
    assert v2["version"] == 2
    assert v2["story_group_id"] == v1["story_group_id"]
    assert v2["parent_story_id"] == v1["id"]
    assert v2["writing_style"] == StoryStyle.SOCIAL_MEDIA_SHORT.value

    # Manual edit creates v3 without overwriting v1 or v2
    v3_resp = story_client.put(
        f"/api/trips/{trip['id']}/stories/{v2['id']}",
        json={"title": "Edited Kyoto Diary", "content": "My final edited story."},
        headers=headers,
    )
    assert v3_resp.status_code == 200
    v3 = v3_resp.json()
    assert v3["version"] == 3
    assert v3["status"] == StoryStatus.REVISED.value
    assert v3["title"] == "Edited Kyoto Diary"

    # Select v3 as final, then switch selection to v1
    sel3 = story_client.post(
        f"/api/trips/{trip['id']}/stories/{v3['id']}/select",
        headers=headers,
    )
    assert sel3.status_code == 200
    assert sel3.json()["is_selected"] is True
    assert sel3.json()["status"] == StoryStatus.FINAL.value

    sel1 = story_client.post(
        f"/api/trips/{trip['id']}/stories/{v1['id']}/select",
        headers=headers,
    )
    assert sel1.status_code == 200
    assert sel1.json()["is_selected"] is True

    selected_list = story_client.get(
        f"/api/trips/{trip['id']}/stories?selected_only=true",
        headers=headers,
    )
    assert selected_list.status_code == 200
    assert [s["id"] for s in selected_list.json()] == [v1["id"]]

    # All 3 versions preserved
    all_versions = story_client.get(f"/api/trips/{trip['id']}/stories", headers=headers)
    assert all_versions.status_code == 200
    assert len(all_versions.json()) == 3

    # Delete v2
    assert (
        story_client.delete(
            f"/api/trips/{trip['id']}/stories/{v2['id']}",
            headers=headers,
        ).status_code
        == 204
    )
    assert (
        story_client.get(
            f"/api/trips/{trip['id']}/stories/{v2['id']}",
            headers=headers,
        ).status_code
        == 404
    )


def test_daily_summaries_and_photo_captions_endpoints(
    story_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Generates chronological daily summaries and grounded photo captions."""
    user, headers, trip = _register_and_create_trip(story_client)
    ids = _seed_rich_trip_memories(story_client, fake_db, user, headers, trip)

    daily_resp = story_client.post(
        f"/api/trips/{trip['id']}/stories/daily-summaries",
        json={"writing_style": StoryStyle.PROFESSIONAL_TRAVEL_BLOG.value},
        headers=headers,
    )
    assert daily_resp.status_code == 200
    assert len(daily_resp.json()["daily_summaries"]) >= 2

    cap_resp = story_client.post(
        f"/api/trips/{trip['id']}/stories/captions",
        json={
            "memory_ids": [ids["m1"], ids["m2"]],
            "writing_style": StoryStyle.EMOTIONAL_NOSTALGIC.value,
        },
        headers=headers,
    )
    assert cap_resp.status_code == 200
    captions = {c["memory_id"]: c for c in cap_resp.json()["captions"]}
    assert captions[ids["m1"]]["based_on_analysis"] is True
    assert captions[ids["m2"]]["based_on_analysis"] is False

    # Rejected or non-photo memories cannot be captioned -> 400
    assert (
        story_client.post(
            f"/api/trips/{trip['id']}/stories/captions",
            json={"memory_ids": [ids["rejected"]]},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        story_client.post(
            f"/api/trips/{trip['id']}/stories/captions",
            json={"memory_ids": [ids["note"]]},
            headers=headers,
        ).status_code
        == 400
    )


def test_story_error_handling_auth_ownership_and_groq_failures(
    story_client: TestClient,
    fake_db: FakeDatabase,
    stub_client: StubGroqStoryClient,
    upload_root: Path,
) -> None:
    """Enforces 401/403/400/429/502/503/504 without leaking secrets."""
    user, alice_headers, trip = _register_and_create_trip(story_client, "Alice", "alice@example.com")
    _, bob_headers, _ = _register_and_create_trip(story_client, "Bob", "bob@example.com")

    # No memories -> 400
    assert (
        story_client.post(
            f"/api/trips/{trip['id']}/stories/generate",
            json={"writing_style": StoryStyle.ADVENTURE_EXCITING.value},
            headers=alice_headers,
        ).status_code
        == 400
    )

    _seed_rich_trip_memories(story_client, fake_db, user, alice_headers, trip)

    # Auth -> 401, Ownership -> 403
    assert story_client.get(f"/api/trips/{trip['id']}/stories").status_code == 401
    assert (
        story_client.get(f"/api/trips/{trip['id']}/stories", headers=bob_headers).status_code
        == 403
    )

    # Groq rate limit -> 429, timeout -> 504, provider error -> 502
    stub_client.raise_error = StoryRateLimitError("Rate limited")
    assert (
        story_client.post(
            f"/api/trips/{trip['id']}/stories/generate",
            json={},
            headers=alice_headers,
        ).status_code
        == 429
    )

    stub_client.raise_error = StoryTimeoutError("Timed out")
    assert (
        story_client.post(
            f"/api/trips/{trip['id']}/stories/generate",
            json={},
            headers=alice_headers,
        ).status_code
        == 504
    )

    stub_client.raise_error = StoryProviderError("Invalid JSON")
    assert (
        story_client.post(
            f"/api/trips/{trip['id']}/stories/generate",
            json={},
            headers=alice_headers,
        ).status_code
        == 502
    )
    stub_client.raise_error = None

    # Missing Groq key -> 503 and never leaks key
    no_key_settings = _make_settings(upload_root, groq_api_key="your_groq_api_key_here")
    story_client.app.dependency_overrides[get_settings] = lambda: no_key_settings  # type: ignore[attr-defined]
    missing_key_resp = story_client.post(
        f"/api/trips/{trip['id']}/stories/generate",
        json={},
        headers=alice_headers,
    )
    assert missing_key_resp.status_code == 503
    assert TEST_GROQ_KEY not in missing_key_resp.text


def test_lifespan_ensures_story_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """FastAPI lifespan should ensure travel_stories indexes when MongoDB is connected."""
    settings = _make_settings(upload_root)
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("main.mongodb_manager.connect", lambda _s: True)
    monkeypatch.setattr("main.mongodb_manager.get_database", lambda: fake_db)
    monkeypatch.setattr("main.mongodb_manager.close", lambda: None)
    monkeypatch.setattr("main.ensure_organization_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_highlight_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_location_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_journal_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_embedding_indexes", lambda _db: None)

    app = create_app()
    with TestClient(app):
        pass

    index_names = [
        kwargs["name"] for _, kwargs in fake_db[TRAVEL_STORIES_COLLECTION].indexes
    ]
    assert TRAVEL_STORIES_TRIP_USER_CREATED_INDEX_NAME in index_names
    assert TRAVEL_STORIES_GROUP_VERSION_INDEX_NAME in index_names
    assert TRAVEL_STORIES_TRIP_USER_SELECTED_INDEX_NAME in index_names


def test_daily_summaries_persist_on_organization_and_support_single_day_regeneration(
    story_client: TestClient,
    fake_db: FakeDatabase,
    stub_client: StubGroqStoryClient,
) -> None:
    """POST /stories/daily-summaries persists summaries on trip_organizations and supports single-day updates."""
    user, headers, trip = _register_and_create_trip(story_client)
    _seed_rich_trip_memories(story_client, fake_db, user, headers, trip)

    # Seed organization document via POST /organize
    org_resp = story_client.post(f"/api/trips/{trip['id']}/organize", headers=headers)
    assert org_resp.status_code == 200

    # Generate all daily summaries
    gen_resp = story_client.post(
        f"/api/trips/{trip['id']}/stories/daily-summaries",
        json={"writing_style": "simple_personal_diary"},
        headers=headers,
    )
    assert gen_resp.status_code == 200
    assert len(gen_resp.json()["daily_summaries"]) >= 1

    # Persisted on GET /organization
    get_org = story_client.get(f"/api/trips/{trip['id']}/organization", headers=headers)
    assert get_org.status_code == 200
    persisted = get_org.json()["daily_summaries"]
    assert len(persisted) >= 1
    assert persisted[0]["is_stale"] is False

    # Single-day regeneration by travel_date
    target_date = persisted[0]["travel_date"]
    single_resp = story_client.post(
        f"/api/trips/{trip['id']}/stories/daily-summaries",
        json={"writing_style": "adventure_exciting", "travel_date": target_date},
        headers=headers,
    )
    assert single_resp.status_code == 200
    assert len(single_resp.json()["daily_summaries"]) == 1
    assert single_resp.json()["daily_summaries"][0]["travel_date"] == target_date


def test_creative_kit_generate_persist_and_update(
    story_client: TestClient,
    fake_db: FakeDatabase,
    stub_client: StubGroqStoryClient,
) -> None:
    """Creative kit generates, persists on GET, and supports user edits via PUT."""
    user, headers, trip = _register_and_create_trip(story_client)
    _seed_rich_trip_memories(story_client, fake_db, user, headers, trip)

    gen = story_client.post(
        f"/api/trips/{trip['id']}/stories/creative-kit",
        json={"writing_style": "simple_personal_diary", "post_length": "short"},
        headers=headers,
    )
    assert gen.status_code == 200
    body = gen.json()
    assert len(body["creative_titles"]) == 2
    assert len(body["instagram_posts"]) == 1
    assert len(body["quotes"]) == 1

    fetched = story_client.get(f"/api/trips/{trip['id']}/stories/creative-kit", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["creative_titles"] == body["creative_titles"]

    upd = story_client.put(
        f"/api/trips/{trip['id']}/stories/creative-kit",
        json={
            "creative_titles": ["Edited Kyoto Title"],
            "instagram_posts": [{"tone": "warm", "text": "Edited IG post"}],
            "facebook_posts": [],
            "short_captions": ["Edited caption"],
            "hashtags": ["#Kyoto"],
            "quotes": [{"theme": "adventure", "text": "Edited quote"}],
            "closing_messages": ["Edited closing"],
        },
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["creative_titles"] == ["Edited Kyoto Title"]


def test_daily_summary_auto_analyzes_only_scoped_day_photos_and_handles_errors() -> None:
    """Generating a day summary analyzes only unanalyzed photos for that day and degrades gracefully."""
    import asyncio
    from datetime import date, datetime, timezone

    from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
    from app.models.memory import MemoryDocument, MemoryType
    from app.schemas.story import DailySummariesGenerateRequest
    from app.schemas.trip import TripResponse
    from app.services.storytelling.story_service import StorytellingService
    from app.services.trips.trip_service import TripService

    fake_db = FakeDatabase()
    settings = _make_settings(Path("."))
    user_id = str(ObjectId())
    trip_id = str(ObjectId())
    now = datetime.now(timezone.utc)

    # Seed trip response via stubbed TripService
    trip_resp = TripResponse(
        id=trip_id,
        user_id=user_id,
        title="Araku Escape",
        destination="Araku Valley",
        start_date=date(2026, 12, 17),
        end_date=date(2026, 12, 18),
        description="Green hills and waterfalls",
        created_at=now,
        updated_at=now,
    )
    stub_trip_service = MagicMock(spec=TripService)
    stub_trip_service.get_trip.return_value = trip_resp

    # Seed Day 1 photo (unanalyzed), Day 1 broken photo, and Day 2 photo (must NOT be analyzed!)
    m_day1_ok = fake_db[MEMORIES_COLLECTION].insert_one(
        MemoryDocument(
            trip_id=trip_id,
            user_id=user_id,
            memory_type=MemoryType.PHOTO,
            original_filename="waterfall.jpg",
            caption="Wonderful time with friends",
            trip_day_number=1,
            trip_day_date=date(2026, 12, 17),
            created_at=now,
            updated_at=now,
        ).to_mongo_dict()
    )
    m_day1_fail = fake_db[MEMORIES_COLLECTION].insert_one(
        MemoryDocument(
            trip_id=trip_id,
            user_id=user_id,
            memory_type=MemoryType.PHOTO,
            original_filename="missing.jpg",
            caption="Corrupt image",
            trip_day_number=1,
            trip_day_date=date(2026, 12, 17),
            created_at=now,
            updated_at=now,
        ).to_mongo_dict()
    )
    m_day2 = fake_db[MEMORIES_COLLECTION].insert_one(
        MemoryDocument(
            trip_id=trip_id,
            user_id=user_id,
            memory_type=MemoryType.PHOTO,
            original_filename="coffee_plantation.jpg",
            caption="Morning coffee walk",
            trip_day_number=2,
            trip_day_date=date(2026, 12, 18),
            created_at=now,
            updated_at=now,
        ).to_mongo_dict()
    )

    day1_ok_id = str(m_day1_ok.inserted_id)
    day1_fail_id = str(m_day1_fail.inserted_id)
    day2_id = str(m_day2.inserted_id)

    analyzed_ids: list[str] = []

    class StubVisionService:
        async def analyze_memory(self, memory_id: str, uid: str) -> None:
            analyzed_ids.append(memory_id)
            assert uid == user_id
            if memory_id == day1_fail_id:
                raise RuntimeError("Simulated unreadable image")
            fake_db[IMAGE_ANALYSES_COLLECTION].insert_one(
                {
                    "memory_id": ObjectId(memory_id),
                    "trip_id": ObjectId(trip_id),
                    "user_id": ObjectId(user_id),
                    "status": AnalysisStatus.COMPLETED.value,
                    "model": "vision-test-model",
                    "attempt_count": 1,
                    "result": {
                        "caption": "Refreshing waterfall surrounded by green mountains",
                        "scene_description": "A cascading waterfall framed by lush green hills.",
                        "natural_elements": ["waterfall", "green mountains"],
                        "objects_detected": [],
                        "buildings_and_landmarks": [],
                        "activities": ["sightseeing"],
                    },
                    "created_at": now,
                    "updated_at": now,
                }
            )

    story_stub = StubGroqStoryClient()
    service = StorytellingService(
        database=fake_db,  # type: ignore[arg-type]
        trip_service=stub_trip_service,
        settings=settings,
        story_client=story_stub,
        vision_service=StubVisionService(),
    )

    resp = asyncio.run(
        service.generate_daily_summaries(
            trip_id=trip_id,
            user_id=user_id,
            payload=DailySummariesGenerateRequest(
                writing_style=StoryStyle.SIMPLE_PERSONAL_DIARY,
                travel_date=date(2026, 12, 17),
            ),
        )
    )

    # Only Day 1 photos were analyzed — Day 2 was untouched.
    assert set(analyzed_ids) == {day1_ok_id, day1_fail_id}
    assert day2_id not in analyzed_ids

    # The freshly saved vision analysis MUST be passed to the story generator!
    assert len(story_stub.daily_calls) == 1
    day1_ctx = story_stub.daily_calls[0]["context"]["chronological_days"][0]
    ok_mem_fact = next(
        m for m in day1_ctx["memories"] if m["verified_facts"]["memory_id"] == day1_ok_id
    )
    assert ok_mem_fact["verified_facts"]["vision_analysis"]["natural_elements"] == [
        "waterfall",
        "green mountains",
    ]
    assert len(resp.daily_summaries) == 1
    assert resp.daily_summaries[0].insufficient_data is False


def test_note_quality_filter_and_travel_date_validation() -> None:
    """Meaningless notes are excluded from summary facts without mutating DB records, and date validation stays strict."""
    from datetime import date, datetime, timezone

    import pytest
    from pydantic import ValidationError

    from app.models.memory import MemoryDocument, MemoryType
    from app.schemas.story import DailySummariesGenerateRequest
    from app.services.storytelling.story_service import StorytellingService, is_meaningful_note

    # Gibberish / punctuation / empty notes rejected
    for junk in [None, "", "   ", "!!!", "??..", ",rlgrgmrgmgmr", "asdfghjkl", "zzzzzz", "bcdfghj"]:
        assert is_meaningful_note(junk) is False, f"Expected junk note to be rejected: {junk!r}"

    # Real user notes / captions preserved
    for valid in [
        "Had a wonderful day with friends.",
        "Sunset at Baga beach",
        "Great view!",
        "Fresh local food",
        "Coffee walk in Araku",
    ]:
        assert is_meaningful_note(valid) is True, f"Expected valid note to be kept: {valid!r}"

    # Valid ISO date passes; empty string is still strictly rejected by Pydantic
    req = DailySummariesGenerateRequest(travel_date="2027-01-06")
    assert req.travel_date == date(2027, 1, 6)
    with pytest.raises(ValidationError):
        DailySummariesGenerateRequest(travel_date="")  # type: ignore[arg-type]

    # _build_memory_fact excludes junk note from verified_facts without mutating MemoryDocument
    now = datetime.now(timezone.utc)
    mem = MemoryDocument(
        id=str(ObjectId()),
        trip_id=str(ObjectId()),
        user_id=str(ObjectId()),
        memory_type=MemoryType.PHOTO,
        caption=",rlgrgmrgmgmr",
        note_text="Had a wonderful day with friends.",
        created_at=now,
        updated_at=now,
    )
    svc = StorytellingService(
        database=None,
        trip_service=MagicMock(),
        settings=_make_settings(Path(".")),
    )
    fact = svc._build_memory_fact(
        memory=mem,
        capture_date=date(2027, 1, 6),
        timestamp_source="exif",
        analysis=None,
        highlight=None,
        manual_location=None,
    )
    assert "caption" not in fact["verified_facts"]
    assert "low_quality_caption_ignored" in fact["uncertain_or_missing"]
    assert fact["verified_facts"]["note_text"] == "Had a wonderful day with friends."
    # Original memory record is never modified.
    assert mem.caption == ",rlgrgmrgmgmr"


def test_regeneration_reexecutes_with_updated_caption_previous_summary_and_rejects_empty() -> None:
    """Regenerating a day re-calls AI with latest caption + previous summary, matches by travel_date, and fails on empty output."""
    import asyncio
    from datetime import date, datetime, timezone

    import pytest
    from fastapi import HTTPException

    from app.models.memory import MemoryDocument, MemoryType
    from app.models.organization import TripOrganizationDocument
    from app.schemas.story import DailySummariesGenerateRequest
    from app.schemas.trip import TripResponse
    from app.services.storytelling.story_service import StorytellingService
    from app.services.trips.trip_service import TripService

    fake_db = FakeDatabase()
    settings = _make_settings(Path("."))
    user_id = str(ObjectId())
    trip_id = str(ObjectId())
    now = datetime.now(timezone.utc)

    trip_resp = TripResponse(
        id=trip_id,
        user_id=user_id,
        title="Family Trip",
        destination="Japan",
        start_date=date(2027, 1, 4),
        end_date=date(2027, 1, 8),
        description="Family trip",
        created_at=now,
        updated_at=now,
    )
    stub_trip_service = MagicMock(spec=TripService)
    stub_trip_service.get_trip.return_value = trip_resp

    # Seed Day 4 (2027-01-07) memory + untouched Day 1 summary in trip_organizations
    mem_ins = fake_db[MEMORIES_COLLECTION].insert_one(
        MemoryDocument(
            trip_id=trip_id,
            user_id=user_id,
            memory_type=MemoryType.PHOTO,
            original_filename="waterfall.jpg",
            caption="Waterfall visit",
            trip_day_number=4,
            trip_day_date=date(2027, 1, 7),
            created_at=now,
            updated_at=now,
        ).to_mongo_dict()
    )
    fake_db["trip_organizations"].insert_one(
        TripOrganizationDocument(
            trip_id=trip_id,
            user_id=user_id,
            memory_count=1,
            daily_summaries=[
                {
                    "day_number": 1,
                    "travel_date": "2027-01-04",
                    "summary": "Day 1 untouched summary.",
                    "source_memory_ids": [],
                    "insufficient_data": False,
                    "is_stale": False,
                }
            ],
            generated_at=now,
            updated_at=now,
        ).to_mongo_dict()
    )

    class DynamicStoryClient(GroqStoryClient):
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []
            self.return_empty = False

        async def generate_daily_summaries(
            self,
            context_payload: dict[str, Any],
            writing_style: StoryStyle,
            instructions: str | None,
            settings: Settings,
            previous_summaries: dict[str, str] | None = None,
        ) -> list[dict[str, Any]]:
            self.calls.append(
                {
                    "context": context_payload,
                    "previous_summaries": previous_summaries,
                }
            )
            if self.return_empty:
                return []
            day_mem = context_payload["chronological_days"][0]["memories"][0]
            caption = day_mem["verified_facts"].get("caption", "")
            return [
                {
                    # Intentionally pass string day_number to verify travel_date-first matching!
                    "day_number": "4",
                    "travel_date": "2027-01-07",
                    "summary": f"Fresh narrative featuring: {caption}",
                    "source_memory_ids": [day_mem["verified_facts"]["memory_id"]],
                }
            ]

    story_client = DynamicStoryClient()
    service = StorytellingService(
        database=fake_db,  # type: ignore[arg-type]
        trip_service=stub_trip_service,
        settings=settings,
        story_client=story_client,
    )

    # 1. Initial generation
    r1 = asyncio.run(
        service.generate_daily_summaries(
            trip_id=trip_id,
            user_id=user_id,
            payload=DailySummariesGenerateRequest(travel_date=date(2027, 1, 7)),
        )
    )
    assert len(r1.daily_summaries) == 1
    assert r1.daily_summaries[0].summary == "Fresh narrative featuring: Waterfall visit"
    assert story_client.calls[0]["previous_summaries"] is None

    # 2. Update the memory's caption
    fake_db[MEMORIES_COLLECTION].docs[mem_ins.inserted_id]["caption"] = (
        "Misty waterfall hike with glowing autumn leaves"
    )

    # 3. Regenerate -> must re-call AI with new caption AND previous summary
    r2 = asyncio.run(
        service.generate_daily_summaries(
            trip_id=trip_id,
            user_id=user_id,
            payload=DailySummariesGenerateRequest(travel_date=date(2027, 1, 7)),
        )
    )
    assert len(story_client.calls) == 2
    assert story_client.calls[1]["previous_summaries"] == {
        "2027-01-07": "Fresh narrative featuring: Waterfall visit"
    }
    assert (
        r2.daily_summaries[0].summary
        == "Fresh narrative featuring: Misty waterfall hike with glowing autumn leaves"
    )

    # Verify MongoDB persisted new Day 4 summary and kept Day 1 untouched
    saved_org = next(iter(fake_db["trip_organizations"].docs.values()))
    by_date = {s["travel_date"]: s["summary"] for s in saved_org["daily_summaries"]}
    assert by_date["2027-01-04"] == "Day 1 untouched summary."
    assert (
        by_date["2027-01-07"]
        == "Fresh narrative featuring: Misty waterfall hike with glowing autumn leaves"
    )

    # 4. Empty AI response must raise 502 (never silent 200 OK!)
    story_client.return_empty = True
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            service.generate_daily_summaries(
                trip_id=trip_id,
                user_id=user_id,
                payload=DailySummariesGenerateRequest(travel_date=date(2027, 1, 7)),
            )
        )
    assert exc_info.value.status_code == 502


def test_photo_social_studio_generate_save_update_and_delete(
    story_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Photo-based Social Media Studio generates from photo analysis and persists CRUD posts."""
    user, headers, trip = _register_and_create_trip(story_client)
    seeded = _seed_rich_trip_memories(story_client, fake_db, user, headers, trip)
    m_photo_id = seeded["m1"]

    # Stub generate_photo_social_content on StubGroqStoryClient
    async def fake_photo_social(
        photo_context: dict[str, Any],
        theme: str,
        platform: str,
        settings: Settings,
    ) -> dict[str, Any]:
        assert photo_context["photo"]["verified_facts"]["memory_id"] == m_photo_id
        return {
            "creative_titles": [f"{theme.title()} Morning in Kyoto"],
            "captions": [f"Golden light at the temple ({platform})."],
            "hashtags": ["#Kyoto", "#TravelStudio"],
            "quotes": ["Quiet mornings stay forever."],
            "photo_description": "Wooden shrine path under autumn trees.",
        }

    # Attach method to the stub client via StorytellingService dependency override or class
    from unittest.mock import patch

    with patch.object(
        StubGroqStoryClient,
        "generate_photo_social_content",
        create=True,
        side_effect=fake_photo_social,
    ):
        gen = story_client.post(
            f"/api/trips/{trip['id']}/stories/social-studio/generate",
            json={"memory_id": m_photo_id, "theme": "cinematic", "platform": "instagram"},
            headers=headers,
        )
    assert gen.status_code == 200
    gen_body = gen.json()
    assert gen_body["creative_titles"] == ["Cinematic Morning in Kyoto"]
    assert gen_body["hashtags"] == ["#Kyoto", "#TravelStudio"]

    saved = story_client.post(
        f"/api/trips/{trip['id']}/stories/social-posts",
        json={
            "memory_id": m_photo_id,
            "theme": "cinematic",
            "platform": "instagram",
            "creative_titles": gen_body["creative_titles"],
            "captions": gen_body["captions"],
            "hashtags": gen_body["hashtags"],
            "quotes": gen_body["quotes"],
            "photo_description": gen_body["photo_description"],
        },
        headers=headers,
    )
    assert saved.status_code == 201
    post_id = saved.json()["id"]

    listed = story_client.get(f"/api/trips/{trip['id']}/stories/social-posts", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    updated = story_client.put(
        f"/api/trips/{trip['id']}/stories/social-posts/{post_id}",
        json={"creative_titles": ["Updated Kyoto Title"]},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["creative_titles"] == ["Updated Kyoto Title"]

    deleted = story_client.delete(
        f"/api/trips/{trip['id']}/stories/social-posts/{post_id}", headers=headers
    )
    assert deleted.status_code == 204


def test_default_groq_models_use_currently_supported_production_models() -> None:
    """Default Groq story and vision models must not fall back to retired models."""
    from app.services.storytelling.groq_story_client import validate_story_configuration

    defaults = Settings(_env_file=None, groq_api_key=TEST_GROQ_KEY)
    assert defaults.groq_story_model == "openai/gpt-oss-120b"
    assert defaults.groq_vision_model == "qwen/qwen3.8-27b"
    assert "llama-3.3-70b-versatile" not in defaults.groq_story_model

    api_key, model = validate_story_configuration(defaults)
    assert api_key == TEST_GROQ_KEY
    assert model == "openai/gpt-oss-120b"







