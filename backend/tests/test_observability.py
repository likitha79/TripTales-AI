"""Unit tests for Langfuse observability, sanitization, and tracing integration."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import numpy as np
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from groq import APITimeoutError, RateLimitError

from app.core.config import Settings
from app.models.memory import MemoryDocument, MemoryType
from app.models.story import StoryStatus, StoryStyle, TravelStoryDocument
from app.schemas.story import StoryRegenerateRequest
from app.schemas.trip import TripResponse
from app.services.computer_vision.groq_vision_client import (
    GroqVisionClient,
    VisionTimeoutError,
)
from app.services.embeddings.embedder import SentenceTransformerEmbedder
from app.services.embeddings.embedding_service import EmbeddingService
from app.services.embeddings.faiss_store import FaissVectorStore
from app.services.storytelling.groq_story_client import (
    GroqStoryClient,
    StoryRateLimitError,
)
from app.services.storytelling.story_service import StorytellingService
from app.utils.observability import (
    LangfuseManager,
    langfuse_manager,
    sanitize_for_observability,
)
from main import create_app


class FakeObservation:
    """In-memory fake Langfuse observation capturing all updates."""

    def __init__(self, name: str, as_type: str, kwargs: dict[str, Any]) -> None:
        self.name = name
        self.as_type = as_type
        self.init_kwargs = kwargs
        self.updates: list[dict[str, Any]] = []

    def update(self, **kwargs: Any) -> "FakeObservation":
        self.updates.append(kwargs)
        return self


class FakeLangfuseClient:
    """In-memory fake Langfuse SDK client for testing without network calls."""

    def __init__(self) -> None:
        self.observations: list[FakeObservation] = []
        self.flushed = False
        self.shut_down = False

    @contextmanager
    def start_as_current_observation(self, **kwargs: Any):
        obs = FakeObservation(
            name=kwargs.get("name", ""),
            as_type=kwargs.get("as_type", "span"),
            kwargs=kwargs,
        )
        self.observations.append(obs)
        yield obs

    def flush(self) -> None:
        self.flushed = True

    def shutdown(self) -> None:
        self.shut_down = True


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuseClient:
    """Activate langfuse_manager with a fake client for the duration of a test."""
    fake_client = FakeLangfuseClient()
    monkeypatch.setattr(langfuse_manager, "_client", fake_client)
    monkeypatch.setattr(langfuse_manager, "_enabled", True)
    monkeypatch.setattr("app.utils.observability.propagate_attributes", lambda **_: _noop_cm())
    return fake_client


@contextmanager
def _noop_cm():
    yield


def test_langfuse_initialization_with_valid_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """LangfuseManager initializes Langfuse SDK when public and secret keys are provided."""
    created_kwargs: list[dict[str, Any]] = []

    class DummyLangfuse:
        def __init__(self, **kwargs: Any) -> None:
            created_kwargs.append(kwargs)

        def flush(self) -> None:
            pass

        def shutdown(self) -> None:
            pass

    monkeypatch.setattr("app.utils.observability.Langfuse", DummyLangfuse)
    manager = LangfuseManager()
    settings = Settings(
        _env_file=None,
        langfuse_public_key="pk-lf-test-123456",
        langfuse_secret_key="sk-lf-test-123456",
        langfuse_host="https://cloud.langfuse.com",
        app_env="testing",
        app_version="1.2.3",
    )

    assert manager.initialize(settings) is True
    assert manager.is_enabled is True
    assert len(created_kwargs) == 1
    assert created_kwargs[0]["public_key"] == "pk-lf-test-123456"
    assert created_kwargs[0]["secret_key"] == "sk-lf-test-123456"
    assert created_kwargs[0]["host"] == "https://cloud.langfuse.com"
    assert created_kwargs[0]["environment"] == "testing"
    assert created_kwargs[0]["release"] == "1.2.3"
    manager.shutdown()
    assert manager.is_enabled is False


def test_langfuse_disabled_when_credentials_absent() -> None:
    """LangfuseManager disables tracing cleanly when credentials are missing or placeholders."""
    manager = LangfuseManager()
    assert manager.initialize(Settings(_env_file=None)) is False
    assert manager.is_enabled is False
    assert manager.client is None

    placeholder_settings = Settings(
        _env_file=None,
        langfuse_public_key="your_langfuse_public_key_here",
        langfuse_secret_key="your_langfuse_secret_key_here",
    )
    assert manager.initialize(placeholder_settings) is False
    assert manager.is_enabled is False


def test_app_startup_and_shutdown_with_langfuse_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FastAPI app starts and shuts down cleanly when Langfuse credentials are absent."""
    disabled_settings = Settings(_env_file=None, mongodb_uri=None)
    monkeypatch.setattr("main.get_settings", lambda: disabled_settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: disabled_settings)

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
    assert langfuse_manager.is_enabled is False


def test_sensitive_data_sanitization() -> None:
    """Base64 image data, API keys, passwords, and JWT/Bearer tokens are redacted."""
    payload = {
        "api_key": "gsk_super_secret_key_1234567890",
        "password": "my-secret-password",
        "jwt_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.abc.def",
        "image_url": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD==",
        "nested": {
            "authorization": "Bearer secret_bearer_token_value_123",
            "note": "Visited Paris with token gsk_1234567890abcdef",
        },
    }
    sanitized = sanitize_for_observability(payload)
    assert sanitized["api_key"] == "[REDACTED]"
    assert sanitized["password"] == "[REDACTED]"
    assert sanitized["jwt_token"] == "[REDACTED]"
    assert sanitized["image_url"] == "[REDACTED_BASE64_IMAGE]"
    assert sanitized["nested"]["authorization"] == "[REDACTED]"
    assert "gsk_1234567890abcdef" not in sanitized["nested"]["note"]
    assert "[REDACTED_SECRET]" in sanitized["nested"]["note"]


@pytest.mark.anyio
async def test_groq_vision_tracing_and_token_usage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_langfuse: FakeLangfuseClient,
) -> None:
    """GroqVisionClient records generation, model, sanitized input, latency, and token usage."""
    img_path = tmp_path / "photo.jpg"
    img_path.write_bytes(b"fake-jpeg-bytes")

    completion = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=(
                        '{"scene_description": "A mountain lake.", '
                        '"caption": "Calm alpine lake.", '
                        '"objects_detected": ["boat"], '
                        '"buildings_and_landmarks": [], '
                        '"natural_elements": ["lake", "mountains"], '
                        '"activities": [], '
                        '"possible_location": null, '
                        '"location_evidence": null, '
                        '"confidence": "medium", '
                        '"uncertainty_notes": null}'
                    )
                )
            )
        ],
        usage=SimpleNamespace(prompt_tokens=120, completion_tokens=45, total_tokens=165),
    )

    mock_async_groq = MagicMock()
    mock_async_groq.chat.completions.create = AsyncMock(return_value=completion)
    mock_async_groq.close = AsyncMock()
    monkeypatch.setattr(
        "app.services.computer_vision.groq_vision_client.AsyncGroq",
        lambda **_: mock_async_groq,
    )

    settings = Settings(_env_file=None, groq_api_key="gsk_test_key_1234567890")
    result = await GroqVisionClient().analyze_image(img_path, "image/jpeg", settings)

    assert result.caption == "Calm alpine lake."
    assert len(fake_langfuse.observations) == 1
    obs = fake_langfuse.observations[0]
    assert obs.name == "groq.vision.analyze_image"
    assert obs.as_type == "generation"
    assert obs.init_kwargs["model"] == settings.groq_vision_model
    assert obs.init_kwargs["input"]["image_url"] == "[REDACTED_BASE64_IMAGE]"
    assert any(u.get("usage_details") == {"input": 120, "output": 45, "total": 165} for u in obs.updates)
    assert any("latency_ms" in (u.get("metadata") or {}) for u in obs.updates)


@pytest.mark.anyio
async def test_groq_vision_error_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_langfuse: FakeLangfuseClient,
) -> None:
    """GroqVisionClient records timeout errors on the Langfuse generation without secrets."""
    img_path = tmp_path / "photo.jpg"
    img_path.write_bytes(b"fake-jpeg-bytes")

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    mock_async_groq = MagicMock()
    mock_async_groq.chat.completions.create = AsyncMock(side_effect=APITimeoutError(request=req))
    mock_async_groq.close = AsyncMock()
    monkeypatch.setattr(
        "app.services.computer_vision.groq_vision_client.AsyncGroq",
        lambda **_: mock_async_groq,
    )

    settings = Settings(_env_file=None, groq_api_key="gsk_test_key_1234567890")
    with pytest.raises(VisionTimeoutError):
        await GroqVisionClient().analyze_image(img_path, "image/jpeg", settings)

    obs = fake_langfuse.observations[0]
    assert any(u.get("level") == "ERROR" for u in obs.updates)
    assert any("timed out" in (u.get("status_message") or "").lower() for u in obs.updates)


@pytest.mark.anyio
async def test_groq_story_error_recording(
    monkeypatch: pytest.MonkeyPatch,
    fake_langfuse: FakeLangfuseClient,
) -> None:
    """GroqStoryClient records rate-limit errors cleanly on the generation observation."""
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(429, request=req)
    mock_async_groq = MagicMock()
    mock_async_groq.chat.completions.create = AsyncMock(
        side_effect=RateLimitError("rate limited", response=resp, body=None)
    )
    mock_async_groq.close = AsyncMock()
    monkeypatch.setattr(
        "app.services.storytelling.groq_story_client.AsyncGroq",
        lambda **_: mock_async_groq,
    )

    settings = Settings(_env_file=None, groq_api_key="gsk_test_key_1234567890")
    with pytest.raises(StoryRateLimitError):
        await GroqStoryClient().generate_story(
            context_payload={"trip": {"title": "Kyoto"}},
            writing_style=StoryStyle.SIMPLE_PERSONAL_DIARY,
            instructions=None,
            include_daily_summaries=False,
            settings=settings,
        )

    obs = fake_langfuse.observations[0]
    assert obs.name == "groq.story.generate"
    assert obs.as_type == "generation"
    assert any(u.get("level") == "ERROR" for u in obs.updates)


@pytest.mark.anyio
async def test_story_regeneration_tracing(
    monkeypatch: pytest.MonkeyPatch,
    fake_langfuse: FakeLangfuseClient,
) -> None:
    """StorytellingService.regenerate_story creates a parent trace and child Groq generation."""
    trip_id = str(ObjectId())
    story_id = str(ObjectId())
    memory_id = str(ObjectId())
    user_id = str(ObjectId())
    now = datetime.now(timezone.utc)

    fake_trip = TripResponse(
        id=trip_id,
        user_id=user_id,
        title="Kyoto Spring",
        destination="Kyoto",
        start_date=date(2025, 4, 1),
        end_date=date(2025, 4, 3),
        description="",
        created_at=now,
        updated_at=now,
    )
    fake_trip_service = MagicMock()
    fake_trip_service.get_trip.return_value = fake_trip

    existing_story = TravelStoryDocument(
        id=story_id,
        user_id=user_id,
        trip_id=trip_id,
        story_group_id="grp-1",
        title="Old Title",
        content="Old Content",
        writing_style=StoryStyle.SIMPLE_PERSONAL_DIARY,
        model="llama-3.3-70b-versatile",
        version=1,
        status=StoryStatus.GENERATED,
        is_selected=False,
        source_memory_ids=[memory_id],
        daily_summaries=[],
        created_at=now,
        updated_at=now,
    )
    regenerated_story = TravelStoryDocument(
        id=str(ObjectId()),
        user_id=user_id,
        trip_id=trip_id,
        story_group_id="grp-1",
        title="New Title",
        content="New Content",
        writing_style=StoryStyle.CINEMATIC_DESCRIPTIVE,
        model="llama-3.3-70b-versatile",
        version=2,
        status=StoryStatus.GENERATED,
        is_selected=False,
        source_memory_ids=[memory_id],
        daily_summaries=[],
        parent_story_id=story_id,
        created_at=now,
        updated_at=now,
    )

    mem_repo = MagicMock()
    mem_repo.list_by_trip.return_value = [
        MemoryDocument(
            id=memory_id,
            trip_id=trip_id,
            user_id=user_id,
            memory_type=MemoryType.NOTE,
            title="Shrine visit",
            note_text="Walked through torii gates",
            created_at=now,
            updated_at=now,
        )
    ]
    analysis_repo = MagicMock()
    analysis_repo.list_by_trip.return_value = []
    hl_repo = MagicMock()
    hl_repo.list_by_trip.return_value = []
    loc_repo = MagicMock()
    loc_repo.list_by_trip.return_value = []
    story_repo = MagicMock()
    story_repo.find_by_id.return_value = existing_story
    story_repo.get_next_version.return_value = 2
    story_repo.insert_story.return_value = regenerated_story

    completion = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content='{"title": "New Title", "content": "New Content", "daily_summaries": []}'
                )
            )
        ],
        usage=SimpleNamespace(prompt_tokens=90, completion_tokens=30, total_tokens=120),
    )
    mock_async_groq = MagicMock()
    mock_async_groq.chat.completions.create = AsyncMock(return_value=completion)
    mock_async_groq.close = AsyncMock()
    monkeypatch.setattr(
        "app.services.storytelling.groq_story_client.AsyncGroq",
        lambda **_: mock_async_groq,
    )

    settings = Settings(_env_file=None, groq_api_key="gsk_test_key_1234567890")
    service = StorytellingService(
        database=MagicMock(),
        trip_service=fake_trip_service,
        settings=settings,
    )
    monkeypatch.setattr(
        service,
        "_get_repositories",
        lambda: (mem_repo, analysis_repo, hl_repo, loc_repo, story_repo),
    )

    result = await service.regenerate_story(
        trip_id=trip_id,
        story_id=story_id,
        user_id=user_id,
        payload=StoryRegenerateRequest(
            writing_style=StoryStyle.CINEMATIC_DESCRIPTIVE,
            include_daily_summaries=False,
        ),
    )

    assert result.version == 2
    names = [o.name for o in fake_langfuse.observations]
    assert "story.regenerate" in names
    assert "groq.story.generate" in names


def test_embedding_and_retrieval_spans(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_langfuse: FakeLangfuseClient,
) -> None:
    """EmbeddingService records FAISS indexing, embedding generation, and semantic retrieval spans."""
    trip_id = str(ObjectId())
    memory_id = str(ObjectId())
    user_id = str(ObjectId())
    now = datetime.now(timezone.utc)

    settings = Settings(_env_file=None, faiss_index_dir=str(tmp_path))
    embedder = SentenceTransformerEmbedder(settings)

    class DummyModel:
        def encode(self, texts: list[str], **_kwargs: Any) -> np.ndarray:
            return np.ones((len(texts), 4), dtype=np.float32)

    monkeypatch.setattr(embedder, "_load_model", lambda: DummyModel())
    vector_store = FaissVectorStore(tmp_path)

    fake_trip_service = MagicMock()
    fake_trip_service.get_trip.return_value = TripResponse(
        id=trip_id,
        user_id=user_id,
        title="Trip",
        destination="Paris",
        start_date=date(2025, 5, 1),
        end_date=date(2025, 5, 2),
        description="",
        created_at=now,
        updated_at=now,
    )

    mem_doc = MemoryDocument(
        id=memory_id,
        trip_id=trip_id,
        user_id=user_id,
        memory_type=MemoryType.NOTE,
        title="Eiffel Tower",
        note_text="Sunset at Champ de Mars",
        created_at=now,
        updated_at=now,
    )
    mem_repo = MagicMock()
    mem_repo.list_by_trip.return_value = [mem_doc]
    analysis_repo = MagicMock()
    analysis_repo.list_by_trip.return_value = []
    loc_repo = MagicMock()
    loc_repo.list_by_trip.return_value = []

    stored_embeddings: dict[str, Any] = {}
    emb_repo = MagicMock()
    emb_repo.list_by_trip.side_effect = lambda *_args: list(stored_embeddings.values())
    emb_repo.upsert_embedding.side_effect = lambda doc: stored_embeddings.__setitem__(
        doc.memory_id, doc
    )

    service = EmbeddingService(
        database=MagicMock(),
        trip_service=fake_trip_service,
        settings=settings,
        embedder=embedder,
        vector_store=vector_store,
    )
    monkeypatch.setattr(
        service,
        "_get_repositories",
        lambda: (mem_repo, analysis_repo, loc_repo, emb_repo),
    )

    index_res = service.index_trip(trip_id, user_id)
    assert index_res.indexed_count == 1

    search_res = service.search_trip(trip_id, user_id, query="sunset tower", top_k=3)
    assert search_res.total_results == 1

    names = [o.name for o in fake_langfuse.observations]
    assert "embeddings.faiss_index" in names
    assert "embeddings.generate" in names
    assert "embeddings.semantic_retrieval" in names
