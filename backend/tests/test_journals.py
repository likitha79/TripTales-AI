"""Unit and integration tests for Module 8: Digital Travel Journal and PDF Export."""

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
from app.models.journal import TRAVEL_JOURNALS_COLLECTION, JournalStatus, JournalTheme
from app.models.location import (
    MEMORY_LOCATIONS_COLLECTION,
    LocationSource,
    VerificationStatus,
)
from app.models.memory import MEMORIES_COLLECTION
from app.models.story import TRAVEL_STORIES_COLLECTION, StoryStatus, StoryStyle
from app.models.trip import TRIPS_COLLECTION
from app.models.user import USERS_COLLECTION
from app.services.journal.journal_repository import (
    TRAVEL_JOURNALS_TRIP_USER_CREATED_INDEX_NAME,
    ensure_journal_indexes,
)
from main import create_app

TEST_JWT_SECRET = "unit-test-journal-jwt-secret-key-do-not-use-in-prod"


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
            TRAVEL_JOURNALS_COLLECTION: FakeCollection(),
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
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_jpeg_bytes(
    color: tuple[int, int, int] = (70, 130, 180),
    exif_dt: str | None = "2026:12:10 10:00:00",
) -> bytes:
    image = Image.new("RGB", (120, 90), color=color)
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
def upload_root(tmp_path: Path) -> Path:
    root = tmp_path / "uploads"
    root.mkdir()
    return root


@pytest.fixture
def journal_client(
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
            "title": "Winter in Kyoto",
            "destination": "Kyoto, Japan",
            "start_date": "2026-12-10",
            "end_date": "2026-12-12",
            "description": "Temples and quiet gardens.",
        },
        headers=headers,
    )
    assert trip_resp.status_code == 201
    return reg.json(), headers, trip_resp.json()


def _seed_journal_sources(
    client: TestClient,
    fake_db: FakeDatabase,
    user: dict[str, Any],
    headers: dict[str, str],
    trip: dict[str, Any],
) -> dict[str, str]:
    p1 = _create_jpeg_bytes((20, 60, 120), exif_dt="2026:12:10 09:00:00")
    p2 = _create_jpeg_bytes((60, 120, 80), exif_dt="2026:12:11 14:00:00")
    p_extra = _create_jpeg_bytes((150, 90, 40), exif_dt="2026:12:11 16:00:00")

    up = client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("temple.jpg", p1, "image/jpeg")),
            ("files", ("garden.jpg", p2, "image/jpeg")),
            ("files", ("lantern.jpg", p_extra, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    m1, m2, m_extra = up.json()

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
                "scene_description": "Wooden temple entrance.",
                "caption": "Morning light at the temple entrance.",
                "objects_detected": ["gate"],
                "buildings_and_landmarks": ["Temple"],
                "natural_elements": ["trees"],
                "activities": ["walking"],
                "confidence": "high",
            },
            "error_message": None,
            "analyzed_at": now,
            "created_at": now,
            "updated_at": now,
        }
    )

    for idx, mid in enumerate([m1["id"], m2["id"]], start=1):
        fake_db[TRIP_HIGHLIGHTS_COLLECTION].insert_one(
            {
                "user_id": ObjectId(user["id"]),
                "trip_id": ObjectId(trip["id"]),
                "memory_id": ObjectId(mid),
                "day_number": idx,
                "travel_date": f"2026-12-1{idx - 1}" if idx == 1 else "2026-12-11",
                "quality_score": 90.0,
                "scene_importance_score": 85.0,
                "diversity_score": 100.0,
                "metadata_score": 100.0,
                "final_score": 91.25,
                "quality_breakdown": {},
                "reasons": ["Highlight"],
                "recommendation_status": RecommendationStatus.RECOMMENDED.value,
                "user_selection_status": UserSelectionStatus.ACCEPTED.value,
                "replaced_by_memory_id": None,
                "generated_at": now,
                "updated_at": now,
            }
        )

    fake_db[MEMORY_LOCATIONS_COLLECTION].insert_one(
        {
            "memory_id": ObjectId(m1["id"]),
            "trip_id": ObjectId(trip["id"]),
            "user_id": ObjectId(user["id"]),
            "latitude": 34.9949,
            "longitude": 135.7850,
            "altitude": None,
            "location_name": "Higashiyama",
            "location_source": LocationSource.MANUAL.value,
            "verification_status": VerificationStatus.USER_CONFIRMED.value,
            "created_at": now,
            "updated_at": now,
        }
    )

    story_res = fake_db[TRAVEL_STORIES_COLLECTION].insert_one(
        {
            "user_id": ObjectId(user["id"]),
            "trip_id": ObjectId(trip["id"]),
            "story_group_id": "group-1",
            "title": "Kyoto Winter Reflections",
            "content": "A calm journey through Kyoto's temples and gardens.",
            "writing_style": StoryStyle.CLASSIC.value if hasattr(StoryStyle, "CLASSIC") else StoryStyle.SIMPLE_PERSONAL_DIARY.value,
            "model": "llama-3.3-70b-versatile",
            "version": 1,
            "status": StoryStatus.FINAL.value,
            "is_selected": True,
            "source_memory_ids": [m1["id"], m2["id"]],
            "daily_summaries": [
                {
                    "day_number": 1,
                    "travel_date": "2026-12-10",
                    "summary": "Visited the wooden temple entrance in Higashiyama.",
                    "source_memory_ids": [m1["id"]],
                },
                {
                    "day_number": 2,
                    "travel_date": "2026-12-11",
                    "summary": "Walked through the peaceful winter garden.",
                    "source_memory_ids": [m2["id"]],
                },
            ],
            "instructions": None,
            "parent_story_id": None,
            "created_at": now,
            "updated_at": now,
        }
    )

    return {
        "m1": m1["id"],
        "m2": m2["id"],
        "extra": m_extra["id"],
        "story_id": str(story_res.inserted_id),
    }


def test_ensure_journal_indexes_creates_expected_index(fake_db: FakeDatabase) -> None:
    """ensure_journal_indexes must create (trip_id, user_id, created_at DESC) index."""
    names = ensure_journal_indexes(fake_db)  # type: ignore[arg-type]
    assert names == [TRAVEL_JOURNALS_TRIP_USER_CREATED_INDEX_NAME]
    recorded = fake_db[TRAVEL_JOURNALS_COLLECTION].indexes
    assert recorded[0][0] == [
        ("trip_id", ASCENDING),
        ("user_id", ASCENDING),
        ("created_at", DESCENDING),
    ]


def test_create_customize_preview_and_export_pdf_preserves_originals(
    journal_client: TestClient,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """Creates journal, customizes theme/chapters/photos, previews, and exports valid PDF."""
    user, headers, trip = _register_and_create_trip(journal_client)
    ids = _seed_journal_sources(journal_client, fake_db, user, headers, trip)

    create_resp = journal_client.post(
        f"/api/trips/{trip['id']}/journals",
        json={"theme": JournalTheme.ELEGANT.value},
        headers=headers,
    )
    assert create_resp.status_code == 201
    journal = create_resp.json()
    assert journal["trip_title"] == "Winter in Kyoto"
    assert journal["theme"] == JournalTheme.ELEGANT.value
    assert journal["total_chapters"] == 2
    assert journal["total_photos"] == 2
    assert journal["cover_photo_memory_id"] == ids["m1"]
    assert journal["chapters"][0]["photos"][0]["caption"] == "Morning light at the temple entrance."
    assert str(upload_root) not in str(journal)

    # Customize: switch theme, reorder chapters, edit chapter text/caption, replace cover
    upd_resp = journal_client.put(
        f"/api/trips/{trip['id']}/journals/{journal['id']}",
        json={
            "cover_title": "My Custom Kyoto Book",
            "cover_subtitle": "Temples and quiet mornings",
            "cover_layout": "editorial",
            "introduction": "Custom introduction text.",
            "theme": JournalTheme.ADVENTURE.value,
            "cover_photo_memory_id": ids["m2"],
            "chapter_order": ["day-2", "day-1"],
            "chapters": [
                {
                    "chapter_id": "day-1",
                    "title": "Higashiyama Morning",
                    "story_text": "Edited story for day 1.",
                    "photos": [
                        {
                            "memory_id": ids["m1"],
                            "caption": "Custom photo caption.",
                        }
                    ],
                }
            ],
            "status": JournalStatus.READY.value,
        },
        headers=headers,
    )
    assert upd_resp.status_code == 200
    updated = upd_resp.json()
    assert updated["cover_title"] == "My Custom Kyoto Book"
    assert updated["theme"] == JournalTheme.ADVENTURE.value
    assert updated["cover_photo_memory_id"] == ids["m2"]
    assert [c["chapter_id"] for c in updated["chapters"]] == ["day-2", "day-1"]
    assert updated["chapters"][1]["photos"][0]["caption"] == "Custom photo caption."

    # Add extra photo & remove m1
    add_resp = journal_client.post(
        f"/api/trips/{trip['id']}/journals/{journal['id']}/photos",
        json={"memory_id": ids["extra"], "chapter_id": "day-2", "caption": "Evening lantern"},
        headers=headers,
    )
    assert add_resp.status_code == 200
    assert add_resp.json()["total_photos"] == 3

    rem_resp = journal_client.delete(
        f"/api/trips/{trip['id']}/journals/{journal['id']}/photos/{ids['m1']}",
        headers=headers,
    )
    assert rem_resp.status_code == 200
    assert rem_resp.json()["total_photos"] == 2

    # Original memory and original story remain untouched
    assert ObjectId(ids["m1"]) in fake_db[MEMORIES_COLLECTION].docs
    orig_story = fake_db[TRAVEL_STORIES_COLLECTION].docs[ObjectId(ids["story_id"])]
    assert orig_story["daily_summaries"][0]["summary"] == "Visited the wooden temple entrance in Higashiyama."

    # Preview endpoint
    prev_resp = journal_client.get(
        f"/api/trips/{trip['id']}/journals/{journal['id']}/preview",
        headers=headers,
    )
    assert prev_resp.status_code == 200
    assert prev_resp.json()["cover_title"] == "My Custom Kyoto Book"

    # Export PDF
    pdf_resp = journal_client.get(
        f"/api/trips/{trip['id']}/journals/{journal['id']}/export/pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert "my_custom_kyoto_book.pdf" in pdf_resp.headers["content-disposition"]
    assert pdf_resp.content.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_resp.content[-64:]
    assert str(upload_root).encode("utf-8") not in pdf_resp.content


def test_pdf_export_handles_missing_photos_and_metadata_gracefully(
    journal_client: TestClient,
) -> None:
    """Exports a valid PDF even when a trip has no photos, stories, or metadata."""
    _, headers, trip = _register_and_create_trip(journal_client)

    create_resp = journal_client.post(
        f"/api/trips/{trip['id']}/journals",
        json={"theme": JournalTheme.MINIMAL.value, "cover_title": "Minimal Empty Trip"},
        headers=headers,
    )
    assert create_resp.status_code == 201
    journal_id = create_resp.json()["id"]

    pdf_resp = journal_client.get(
        f"/api/trips/{trip['id']}/journals/{journal_id}/export/pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")


def test_journal_auth_ownership_validation_and_delete(
    journal_client: TestClient,
    fake_db: FakeDatabase,
) -> None:
    """Enforces 401/403/400/503 and deletes journal without deleting trip memories."""
    user, alice_headers, trip = _register_and_create_trip(journal_client, "Alice", "alice@example.com")
    _, bob_headers, _ = _register_and_create_trip(journal_client, "Bob", "bob@example.com")
    ids = _seed_journal_sources(journal_client, fake_db, user, alice_headers, trip)

    journal = journal_client.post(
        f"/api/trips/{trip['id']}/journals",
        json={},
        headers=alice_headers,
    ).json()

    assert journal_client.get(f"/api/trips/{trip['id']}/journals").status_code == 401
    assert (
        journal_client.get(
            f"/api/trips/{trip['id']}/journals/{journal['id']}", headers=bob_headers
        ).status_code
        == 403
    )
    assert (
        journal_client.get(
            f"/api/trips/{trip['id']}/journals/{journal['id']}/export/pdf",
            headers=bob_headers,
        ).status_code
        == 403
    )

    # Delete journal -> 204, memories untouched
    assert (
        journal_client.delete(
            f"/api/trips/{trip['id']}/journals/{journal['id']}",
            headers=alice_headers,
        ).status_code
        == 204
    )
    assert ObjectId(ids["m1"]) in fake_db[MEMORIES_COLLECTION].docs

    # DB unavailable -> 503
    journal_client.app.dependency_overrides[get_database] = lambda: None  # type: ignore[attr-defined]
    assert (
        journal_client.get(f"/api/trips/{trip['id']}/journals", headers=alice_headers).status_code
        == 503
    )


def test_lifespan_ensures_journal_indexes_when_connected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """FastAPI lifespan should ensure travel_journals indexes when MongoDB is connected."""
    settings = _make_settings(upload_root)
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("main.mongodb_manager.connect", lambda _s: True)
    monkeypatch.setattr("main.mongodb_manager.get_database", lambda: fake_db)
    monkeypatch.setattr("main.mongodb_manager.close", lambda: None)
    monkeypatch.setattr("main.ensure_organization_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_highlight_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_location_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_story_indexes", lambda _db: None)
    monkeypatch.setattr("main.ensure_embedding_indexes", lambda _db: None)

    app = create_app()
    with TestClient(app):
        pass

    index_names = [
        kwargs["name"] for _, kwargs in fake_db[TRAVEL_JOURNALS_COLLECTION].indexes
    ]
    assert TRAVEL_JOURNALS_TRIP_USER_CREATED_INDEX_NAME in index_names


def test_journal_chronological_days_cover_exclusion_and_note_filtering(
    journal_client: TestClient,
) -> None:
    """Chapters calculate day_number from trip.start_date, exclude dedicated cover photo, and filter gibberish notes."""
    _, headers, trip = _register_and_create_trip(
        journal_client, name="Book Author", email="book@example.com"
    )
    p1 = _create_jpeg_bytes((20, 60, 120), exif_dt="2026:12:10 09:00:00")
    p2 = _create_jpeg_bytes((60, 120, 80), exif_dt="2026:12:11 14:00:00")
    p3 = _create_jpeg_bytes((150, 90, 40), exif_dt="2026:12:12 16:00:00")

    up = journal_client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("cover.jpg", p1, "image/jpeg")),
            ("files", ("day2.jpg", p2, "image/jpeg")),
            ("files", ("day3.jpg", p3, "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    m_cover, m_day2, m_day3 = up.json()

    # Add a random-character note on Day 2 (should be filtered out)
    note_resp = journal_client.post(
        f"/api/trips/{trip['id']}/memories/notes",
        json={"title": "Noise", "content": ",rlgrgmrgmgmr", "created_date": "2026-12-11"},
        headers=headers,
    )
    assert note_resp.status_code == 201

    create_resp = journal_client.post(
        f"/api/trips/{trip['id']}/journals",
        json={
            "theme": JournalTheme.CLASSIC.value,
            "cover_photo_memory_id": m_cover["id"],
            "exclude_cover_from_chapters": True,
            "introduction": "Opening page of our Kyoto trip.",
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    journal = create_resp.json()

    # Cover photo is excluded from ordinary chapters -> only Day 2 and Day 3 remain
    assert [ch["day_number"] for ch in journal["chapters"]] == [2, 3]
    assert [ch["chapter_id"] for ch in journal["chapters"]] == ["day-2", "day-3"]
    assert journal["chapters"][0]["travel_date"] == "2026-12-11"
    assert journal["chapters"][1]["travel_date"] == "2026-12-12"
    chapter_photo_ids = [
        p["memory_id"] for ch in journal["chapters"] for p in ch["photos"]
    ]
    assert m_cover["id"] not in chapter_photo_ids
    assert m_day2["id"] in chapter_photo_ids
    assert m_day3["id"] in chapter_photo_ids
    assert ",rlgrgmrgmgmr" not in journal["chapters"][0]["story_text"]

    pdf_resp = journal_client.get(
        f"/api/trips/{trip['id']}/journals/{journal['id']}/export/pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")
    # Cover (Page 1) + Intro (Page 2) + 2 Chapters (Pages 3 & 4) = 4 pages
    assert pdf_resp.content.count(b"/Type /Page\n") + pdf_resp.content.count(b"/Type /Page ") >= 4

