"""Pydantic schemas for Intelligent Travel Memory Organization endpoints."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.memory import MemoryType


class OrganizedMemoryRef(BaseModel):
    """Lightweight reference to an organized memory without duplicating media."""

    memory_id: str
    memory_type: MemoryType
    title: str | None = None
    original_filename: str | None = None
    caption: str | None = None
    effective_date: date
    effective_timestamp: str
    timestamp_source: Literal["selected_trip_day", "exif", "video_metadata", "upload_created_at"]
    category: str
    location_label: str
    gps: dict[str, float | None] | None = None


class TimelineDayGroup(BaseModel):
    """Chronological day-wise grouping of trip memories."""

    day_number: int | None = None
    date: date
    label: str
    is_within_trip_dates: bool
    memory_count: int
    memories: list[OrganizedMemoryRef] = Field(default_factory=list)


class LocationGroup(BaseModel):
    """Location-based grouping of memories using GPS or reliable AI context."""

    group_id: str
    label: str
    source: Literal["gps_cluster", "ai_confirmed", "unknown"]
    is_location_known: bool
    centroid_latitude: float | None = None
    centroid_longitude: float | None = None
    memory_count: int
    memory_ids: list[str] = Field(default_factory=list)
    memories: list[OrganizedMemoryRef] = Field(default_factory=list)


class ActivityCategoryGroup(BaseModel):
    """Activity-based categorization summary."""

    category: str
    memory_count: int
    memory_ids: list[str] = Field(default_factory=list)


class DuplicateGroup(BaseModel):
    """Exact duplicate media group identified by SHA-256 content hash."""

    group_id: str
    sha256: str
    file_size_bytes: int | None = None
    duplicate_count: int
    memory_ids: list[str] = Field(default_factory=list)
    filenames: list[str] = Field(default_factory=list)


class VisualSimilarityInfo(BaseModel):
    """Status and architecture metadata for visual similarity detection."""

    status: Literal["not_configured", "available"] = "not_configured"
    architecture: str = "HuggingFace Sentence Transformers + FAISS"
    note: str
    similar_groups: list[dict[str, Any]] = Field(default_factory=list)


class DuplicateReportResponse(BaseModel):
    """Combined exact duplicate and visual similarity report for a trip."""

    trip_id: str
    exact_duplicate_groups: list[DuplicateGroup] = Field(default_factory=list)
    total_duplicate_files: int = 0
    visual_similarity: VisualSimilarityInfo


class AlbumResponse(BaseModel):
    """Logical travel album referencing existing memory IDs."""

    album_id: str
    title: str
    album_type: Literal["day", "location", "category"]
    description: str
    memory_count: int
    memory_ids: list[str] = Field(default_factory=list)


class PersistedDaySummary(BaseModel):
    """Persisted AI day summary stored on `trip_organizations`."""

    day_number: int = Field(..., ge=1)
    travel_date: date
    summary: str = Field(..., min_length=1)
    source_memory_ids: list[str] = Field(default_factory=list)
    insufficient_data: bool = False
    is_stale: bool = False
    model: str | None = None
    writing_style: str | None = None
    updated_at: datetime | None = None


class TripOrganizationResponse(BaseModel):
    """Full intelligent organization result for a trip."""

    id: str
    trip_id: str
    user_id: str
    memory_count: int
    timeline: list[TimelineDayGroup] = Field(default_factory=list)
    location_groups: list[LocationGroup] = Field(default_factory=list)
    category_groups: list[ActivityCategoryGroup] = Field(default_factory=list)
    albums: list[AlbumResponse] = Field(default_factory=list)
    duplicates: DuplicateReportResponse
    daily_summaries: list[PersistedDaySummary] = Field(default_factory=list)
    generated_at: datetime
    updated_at: datetime


class PresentationMediaItem(BaseModel):
    """Media card displayed inside a presentation day slide."""

    memory_id: str
    memory_type: str
    filename: str | None = None
    thumbnail_url: str | None = None
    caption: str | None = None
    ai_description: str | None = None
    location_name: str | None = None
    is_highlight: bool = False


class PresentationSlideItem(BaseModel):
    """Single slide in a chronological travel memory presentation."""

    slide_id: str
    slide_type: Literal["title", "day", "closing"]
    title: str
    subtitle: str | None = None
    day_number: int | None = None
    travel_date: date | None = None
    summary: str | None = None
    locations: list[str] = Field(default_factory=list)
    media: list[PresentationMediaItem] = Field(default_factory=list)
    highlights: list[PresentationMediaItem] = Field(default_factory=list)
    quotation: str | None = None


class PosterConfig(BaseModel):
    """Customizable template-based travel poster configuration using uploaded trip photos."""

    title: str = ""
    subtitle: str = ""
    travel_dates: str = ""
    style: Literal["classic_frame", "editorial_split", "minimal_polaroid"] = "classic_frame"
    photo_memory_id: str | None = None


class PresentationUpdateRequest(BaseModel):
    """Request payload for saving presentation theme, closing quote, and poster settings."""

    theme: Literal["classic", "minimal", "adventure", "elegant"] = "classic"
    closing_quote: str | None = Field(default=None, max_length=500)
    poster: PosterConfig | None = None


class TravelPresentationResponse(BaseModel):
    """Complete travel presentation slideshow and poster state for an owned trip."""

    trip_id: str
    trip_title: str
    destination: str
    start_date: date
    end_date: date
    theme: Literal["classic", "minimal", "adventure", "elegant"] = "classic"
    closing_quote: str | None = None
    poster: PosterConfig
    slides: list[PresentationSlideItem] = Field(default_factory=list)
    image_generation_provider: str = "template_uploaded_photos"
