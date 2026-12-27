"""Unit tests for Prometheus metrics exposition, HTTP middleware, and service counters."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import numpy as np
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from groq import APITimeoutError
from prometheus_client import REGISTRY
from prometheus_client.parser import text_string_to_metric_families

from app.core.config import Settings
from app.models.memory import MemoryDocument, MemoryType
from app.schemas.trip import TripResponse
from app.services.computer_vision.groq_vision_client import (
    GroqVisionClient,
    VisionTimeoutError,
)
from app.services.embeddings.embedder import SentenceTransformerEmbedder
from app.services.embeddings.embedding_service import EmbeddingService
from app.services.embeddings.faiss_store import FaissVectorStore
from app.utils.metrics import (
    record_image_analysis,
    record_story_generation,
    record_story_regeneration,
)


def _metric_sample_value(
    metric_name: str,
    labels: dict[str, str],
) -> float:
    value = REGISTRY.get_sample_value(metric_name, labels)
    return float(value) if value is not None else 0.0


def test_metrics_endpoint_exposition_format(client: TestClient) -> None:
    """GET /metrics returns valid Prometheus text exposition format."""
    client.get("/health")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]

    families = list(text_string_to_metric_families(response.text))
    family_names = {family.name for family in families}
    assert "triptales_http_requests" in family_names or "triptales_http_requests_total" in family_names
    assert "triptales_http_request_duration_seconds" in family_names


def test_http_request_counting_and_duration(client: TestClient) -> None:
    """HTTP middleware increments request counter and records duration by method/endpoint/status."""
    before_count = _metric_sample_value(
        "triptales_http_requests_total",
        {"method": "GET", "endpoint": "/health", "status_code": "200"},
    )
    before_dur_count = _metric_sample_value(
        "triptales_http_request_duration_seconds_count",
        {"method": "GET", "endpoint": "/health"},
    )

    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    after_count = _metric_sample_value(
        "triptales_http_requests_total",
        {"method": "GET", "endpoint": "/health", "status_code": "200"},
    )
    after_dur_count = _metric_sample_value(
        "triptales_http_request_duration_seconds_count",
        {"method": "GET", "endpoint": "/health"},
    )
    assert after_count == before_count + 1.0
    assert after_dur_count == before_dur_count + 1.0


def test_no_sensitive_or_high_cardinality_labels(client: TestClient) -> None:
    """Metrics never expose user IDs, trip IDs, memory IDs, or raw URLs in labels."""
    fake_trip_id = "65f000000000000000000001"
    client.get(f"/api/trips/{fake_trip_id}")
    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert fake_trip_id not in metrics_resp.text

    forbidden_label_keys = {
        "user_id",
        "trip_id",
        "memory_id",
        "api_key",
        "secret",
        "token",
        "raw_url",
    }
    for family in text_string_to_metric_families(metrics_resp.text):
        for sample in family.samples:
            assert not (forbidden_label_keys & set(sample.labels.keys()))


def test_metrics_failure_does_not_break_requests(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If Prometheus metric recording raises internally, HTTP responses still succeed."""
    def _broken_labels(*_args, **_kwargs):
        raise RuntimeError("simulated prometheus failure")

    monkeypatch.setattr("app.utils.metrics.HTTP_REQUESTS_TOTAL.labels", _broken_labels)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.anyio
async def test_groq_vision_metrics_and_error_counter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GroqVisionClient records request duration and error counters on timeout."""
    img_path = tmp_path / "photo.jpg"
    img_path.write_bytes(b"fake-jpeg")

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    mock_async_groq = MagicMock()
    mock_async_groq.chat.completions.create = AsyncMock(side_effect=APITimeoutError(request=req))
    mock_async_groq.close = AsyncMock()
    monkeypatch.setattr(
        "app.services.computer_vision.groq_vision_client.AsyncGroq",
        lambda **_: mock_async_groq,
    )

    settings = Settings(_env_file=None, groq_api_key="gsk_test_key_1234567890")
    before_err = _metric_sample_value(
        "triptales_groq_api_errors_total",
        {"operation": "vision_analyze", "error_type": "timeout"},
    )
    before_hist = _metric_sample_value(
        "triptales_groq_api_request_duration_seconds_count",
        {"operation": "vision_analyze", "model": settings.groq_vision_model},
    )

    with pytest.raises(VisionTimeoutError):
        await GroqVisionClient().analyze_image(img_path, "image/jpeg", settings)

    assert (
        _metric_sample_value(
            "triptales_groq_api_errors_total",
            {"operation": "vision_analyze", "error_type": "timeout"},
        )
        == before_err + 1.0
    )
    assert (
        _metric_sample_value(
            "triptales_groq_api_request_duration_seconds_count",
            {"operation": "vision_analyze", "model": settings.groq_vision_model},
        )
        == before_hist + 1.0
    )


def test_service_counters_and_embedding_search_metrics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Service metric helpers and EmbeddingService update Prometheus counters and histograms."""
    before_img = _metric_sample_value("triptales_image_analysis_requests_total", {"status": "success"})
    before_story = _metric_sample_value(
        "triptales_story_generation_requests_total",
        {"operation": "generate", "status": "success"},
    )
    before_regen = _metric_sample_value("triptales_story_regeneration_requests_total", {"status": "success"})

    record_image_analysis("success")
    record_story_generation("generate", "success")
    record_story_regeneration("success")

    assert _metric_sample_value("triptales_image_analysis_requests_total", {"status": "success"}) == before_img + 1.0
    assert (
        _metric_sample_value(
            "triptales_story_generation_requests_total",
            {"operation": "generate", "status": "success"},
        )
        == before_story + 1.0
    )
    assert _metric_sample_value("triptales_story_regeneration_requests_total", {"status": "success"}) == before_regen + 1.0

    trip_id = str(ObjectId())
    memory_id = str(ObjectId())
    user_id = str(ObjectId())
    now = datetime.now(timezone.utc)

    settings = Settings(_env_file=None, faiss_index_dir=str(tmp_path))
    embedder = SentenceTransformerEmbedder(settings)

    class DummyModel:
        def encode(self, texts: list[str], **_kwargs) -> np.ndarray:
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
        title="Louvre",
        note_text="Morning walk",
        created_at=now,
        updated_at=now,
    )
    mem_repo = MagicMock()
    mem_repo.list_by_trip.return_value = [mem_doc]
    analysis_repo = MagicMock()
    analysis_repo.list_by_trip.return_value = []
    loc_repo = MagicMock()
    loc_repo.list_by_trip.return_value = []

    stored_embeddings: dict[str, object] = {}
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

    before_faiss = _metric_sample_value(
        "triptales_faiss_indexing_operations_total",
        {"operation": "index_trip", "status": "success"},
    )
    before_search = _metric_sample_value(
        "triptales_semantic_search_requests_total",
        {"status": "success"},
    )
    before_emb = _metric_sample_value("triptales_embedding_generations_total", {"status": "success"})

    service.index_trip(trip_id, user_id)
    service.search_trip(trip_id, user_id, query="louvre", top_k=3)

    assert (
        _metric_sample_value(
            "triptales_faiss_indexing_operations_total",
            {"operation": "index_trip", "status": "success"},
        )
        == before_faiss + 1.0
    )
    assert (
        _metric_sample_value(
            "triptales_semantic_search_requests_total",
            {"status": "success"},
        )
        == before_search + 1.0
    )
    assert _metric_sample_value("triptales_embedding_generations_total", {"status": "success"}) >= before_emb + 2.0


def test_groq_token_usage_metrics_record_and_handle_missing_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Groq token counters increment for input/output/total and ignore missing or failing usage."""
    from app.utils.metrics import GROQ_TOKENS_TOTAL, record_groq_call

    op = "groq.story.generate"
    model = "openai/gpt-oss-120b"
    before_in = _metric_sample_value(
        "triptales_groq_tokens_total",
        {"operation": op, "model": model, "token_type": "input"},
    )
    before_out = _metric_sample_value(
        "triptales_groq_tokens_total",
        {"operation": op, "model": model, "token_type": "output"},
    )
    before_tot = _metric_sample_value(
        "triptales_groq_tokens_total",
        {"operation": op, "model": model, "token_type": "total"},
    )

    record_groq_call(
        op,
        model,
        0.42,
        usage_details={"input": 120, "output": 45, "total": 165},
    )

    assert (
        _metric_sample_value(
            "triptales_groq_tokens_total",
            {"operation": op, "model": model, "token_type": "input"},
        )
        == before_in + 120.0
    )
    assert (
        _metric_sample_value(
            "triptales_groq_tokens_total",
            {"operation": op, "model": model, "token_type": "output"},
        )
        == before_out + 45.0
    )
    assert (
        _metric_sample_value(
            "triptales_groq_tokens_total",
            {"operation": op, "model": model, "token_type": "total"},
        )
        == before_tot + 165.0
    )

    # Missing usage_details should not error or alter token counters
    record_groq_call(op, model, 0.15, usage_details=None)
    assert (
        _metric_sample_value(
            "triptales_groq_tokens_total",
            {"operation": op, "model": model, "token_type": "total"},
        )
        == before_tot + 165.0
    )

    # Metric recording failure must never propagate exceptions
    def _boom(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("prometheus failure")

    monkeypatch.setattr(GROQ_TOKENS_TOTAL, "labels", _boom)
    record_groq_call(
        op,
        model,
        0.1,
        usage_details={"input": 10, "output": 5, "total": 15},
    )
