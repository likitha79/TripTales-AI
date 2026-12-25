"""Pydantic schemas for HuggingFace Embeddings and FAISS Semantic Search endpoints."""

from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.models.memory import MemoryType


class IndexTripEmbeddingsResponse(BaseModel):
    """Summary of indexing or rebuilding a trip's memory embeddings."""

    trip_id: str
    model_name: str
    indexed_count: int
    updated_count: int
    skipped_count: int
    removed_count: int
    total_vectors: int


class EmbeddingStatusResponse(BaseModel):
    """Current synchronization status between MongoDB and FAISS for a trip."""

    trip_id: str
    model_name: str
    indexed_memories: int
    faiss_total_vectors: int
    synchronized: bool
    total_memories: int = 0
    missing_embeddings: int = 0
    index_available: bool = True
    load_error: str | None = None


class SemanticSearchRequest(BaseModel):
    """Request payload for natural-language semantic memory search."""

    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=50)

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Search query cannot be blank.")
        return cleaned


class SemanticSearchHit(BaseModel):
    """Single semantically matched memory returned by FAISS + MongoDB."""

    memory_id: str
    trip_id: str
    memory_type: MemoryType
    score: float
    matched_text: str
    caption: str | None = None
    ai_caption: str | None = None
    title: str | None = None
    original_filename: str | None = None
    capture_date: date
    trip_day_number: int | None = None
    trip_day_date: date | None = None
    thumbnail_url: str | None = None
    location_name: str | None = None


class SemanticSearchResponse(BaseModel):
    """Top-k semantic search results for an owned trip."""

    trip_id: str
    query: str
    model_name: str
    top_k: int
    total_results: int
    results: list[SemanticSearchHit] = Field(default_factory=list)
    searched_at: datetime
    diagnostic_status: str = "ok"
    indexed_memories: int = 0
    total_memories: int = 0
    min_score: float = 0.0
