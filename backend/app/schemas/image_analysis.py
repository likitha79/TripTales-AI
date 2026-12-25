"""Pydantic schemas for AI-based image understanding endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.image_analysis import AnalysisStatus


def _normalize_str_list(value: object) -> list[str]:
    """Coerce model list outputs into clean, non-empty strings."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("Expected a list of strings.")
    cleaned: list[str] = []
    for item in value:
        if isinstance(item, str):
            text = item.strip()
            if text:
                cleaned.append(text)
    return cleaned


class ImageAnalysisResult(BaseModel):
    """Structured AI understanding extracted from a travel photograph."""

    scene_description: str = Field(..., min_length=1, max_length=2000)
    caption: str = Field(..., min_length=1, max_length=500)
    objects_detected: list[str] = Field(default_factory=list)
    buildings_and_landmarks: list[str] = Field(default_factory=list)
    natural_elements: list[str] = Field(default_factory=list)
    activities: list[str] = Field(default_factory=list)
    possible_location: str | None = Field(default=None, max_length=300)
    location_evidence: str | None = Field(default=None, max_length=500)
    confidence: Literal["high", "medium", "low"] = "medium"
    uncertainty_notes: str | None = Field(default=None, max_length=1000)

    @field_validator("scene_description", "caption")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator(
        "objects_detected",
        "buildings_and_landmarks",
        "natural_elements",
        "activities",
        mode="before",
    )
    @classmethod
    def clean_lists(cls, value: object) -> list[str]:
        return _normalize_str_list(value)

    @field_validator("possible_location", "location_evidence", "uncertainty_notes")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ImageAnalysisResponse(BaseModel):
    """Public response for photo AI analysis status and structured results."""

    id: str
    memory_id: str
    trip_id: str
    user_id: str
    status: AnalysisStatus
    model: str
    attempt_count: int
    result: ImageAnalysisResult | None = None
    error_message: str | None = None
    analyzed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
