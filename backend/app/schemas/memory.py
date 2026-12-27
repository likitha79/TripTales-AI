"""Pydantic schemas for Multimodal Memory Upload and Retrieval endpoints."""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models.memory import MemoryType


class NoteCreateRequest(BaseModel):
    """Request payload for adding a personal travel note to a trip or attaching to media."""

    title: str | None = Field(default=None, max_length=150)
    content: str = Field(..., min_length=1, max_length=5000)
    trip_day_number: int | None = Field(default=None, ge=1)
    trip_day_date: date | None = None
    target_memory_id: str | None = None

    @field_validator("title", "target_memory_id")
    @classmethod
    def clean_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Note content cannot be blank.")
        return cleaned


class MemoryNoteUpdateRequest(BaseModel):
    """Request payload for adding, editing, or clearing a note on an owned memory."""

    note_text: str | None = Field(default=None, max_length=5000)
    title: str | None = Field(default=None, max_length=150)

    @field_validator("note_text", "title")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class MemoryResponse(BaseModel):
    """Public memory response without internal MongoDB fields or absolute disk paths."""

    id: str
    trip_id: str
    user_id: str
    memory_type: MemoryType
    original_filename: str | None = None
    content_type: str | None = None
    file_size_bytes: int | None = None
    storage_path: str | None = None
    cloudinary_url: str | None = None
    cloudinary_public_id: str | None = None
    storage_provider: str = "local"
    title: str | None = None
    note_text: str | None = None
    caption: str | None = None
    trip_day_number: int | None = None
    trip_day_date: date | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
