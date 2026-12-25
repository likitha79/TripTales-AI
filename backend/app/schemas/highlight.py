"""Pydantic schemas for Smart Memory Highlights endpoints."""

from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.highlight import RecommendationStatus, UserSelectionStatus


class QualityBreakdown(BaseModel):
    """Normalized component scores (0-100) from OpenCV photo quality assessment."""

    sharpness_score: float = Field(..., ge=0.0, le=100.0)
    resolution_score: float = Field(..., ge=0.0, le=100.0)
    exposure_score: float = Field(..., ge=0.0, le=100.0)
    usability_score: float = Field(..., ge=0.0, le=100.0)
    laplacian_variance: float = Field(..., ge=0.0)
    width: int = Field(..., ge=0)
    height: int = Field(..., ge=0)
    is_readable: bool = True


class HighlightGenerateRequest(BaseModel):
    """Optional parameters for generating or regenerating trip highlights."""

    count_per_day: int | None = Field(default=None, ge=1, le=20)
    preserve_user_decisions: bool = True


class HighlightReplaceRequest(BaseModel):
    """Request payload for replacing a highlight on a travel day."""

    old_memory_id: str = Field(..., min_length=1)
    new_memory_id: str = Field(..., min_length=1)


class HighlightItemResponse(BaseModel):
    """Public representation of a single highlight recommendation or user selection."""

    id: str
    trip_id: str
    user_id: str
    memory_id: str
    day_number: int
    travel_date: date
    quality_score: float
    scene_importance_score: float
    diversity_score: float
    metadata_score: float
    final_score: float
    quality_breakdown: QualityBreakdown
    reasons: list[str] = Field(default_factory=list)
    recommendation_status: RecommendationStatus
    user_selection_status: UserSelectionStatus
    replaced_by_memory_id: str | None = None
    generated_at: datetime
    updated_at: datetime


class DayHighlightsResponse(BaseModel):
    """Day-wise highlight recommendations and eligible candidates."""

    day_number: int
    travel_date: date
    recommended: list[HighlightItemResponse] = Field(default_factory=list)
    candidates: list[HighlightItemResponse] = Field(default_factory=list)


class TripHighlightsResponse(BaseModel):
    """Full highlight generation/retrieval response for a trip."""

    trip_id: str
    count_per_day: int
    total_recommended: int
    total_accepted: int
    days: list[DayHighlightsResponse] = Field(default_factory=list)
