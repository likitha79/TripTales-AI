"""Pydantic schemas for Module 8: Digital Travel Journal and PDF Export."""

from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.models.journal import JournalStatus, JournalTheme


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class JournalPhotoItem(BaseModel):
    """Photo entry inside a digital travel journal chapter."""

    memory_id: str
    caption: str | None = Field(default=None, max_length=1000)
    location_name: str | None = Field(default=None, max_length=200)
    capture_date: date | None = None
    thumbnail_url: str | None = None

    @field_validator("caption", "location_name")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class JournalChapterItem(BaseModel):
    """Chronological or user-ordered chapter in a digital travel journal."""

    chapter_id: str = Field(..., min_length=1, max_length=100)
    day_number: int = Field(..., ge=1)
    travel_date: date | None = None
    title: str = Field(..., min_length=1, max_length=200)
    story_text: str = Field(default="", max_length=20000)
    location_names: list[str] = Field(default_factory=list)
    photos: list[JournalPhotoItem] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Chapter title cannot be blank.")
        return cleaned


class JournalCreateRequest(BaseModel):
    """Request payload for creating a digital travel journal for a trip."""

    cover_title: str | None = Field(default=None, min_length=1, max_length=200)
    cover_subtitle: str | None = Field(default=None, max_length=250)
    cover_layout: str = Field(default="centered", pattern="^(centered|editorial|framed)$")
    introduction: str | None = Field(default=None, max_length=3000)
    theme: JournalTheme = JournalTheme.CLASSIC
    story_id: str | None = None
    cover_photo_memory_id: str | None = None
    photo_memory_ids: list[str] | None = None
    exclude_cover_from_chapters: bool = False

    @field_validator("cover_title", "cover_subtitle", "introduction")
    @classmethod
    def clean_fields(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class JournalChapterUpdate(BaseModel):
    """Editable fields for an existing journal chapter."""

    chapter_id: str = Field(..., min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    story_text: str | None = Field(default=None, max_length=20000)
    photos: list[JournalPhotoItem] | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class JournalUpdateRequest(BaseModel):
    """Request payload for customizing a digital travel journal."""

    cover_title: str | None = Field(default=None, min_length=1, max_length=200)
    cover_subtitle: str | None = Field(default=None, max_length=250)
    cover_layout: str | None = Field(default=None, pattern="^(centered|editorial|framed)$")
    introduction: str | None = Field(default=None, max_length=3000)
    theme: JournalTheme | None = None
    cover_photo_memory_id: str | None = None
    narrative_text: str | None = Field(default=None, max_length=30000)
    chapter_order: list[str] | None = None
    chapters: list[JournalChapterUpdate] | None = None
    status: JournalStatus | None = None

    @field_validator("cover_title", "cover_subtitle", "introduction", "narrative_text")
    @classmethod
    def clean_fields(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class JournalPhotoAddRequest(BaseModel):
    """Request payload for adding a trip photo to a journal."""

    memory_id: str
    chapter_id: str | None = None
    caption: str | None = Field(default=None, max_length=1000)

    @field_validator("caption")
    @classmethod
    def clean_caption(cls, value: str | None) -> str | None:
        return _clean_optional(value)


class TravelJournalResponse(BaseModel):
    """Public representation of a customizable digital travel journal."""

    id: str
    user_id: str
    trip_id: str
    trip_title: str
    destination: str
    start_date: date
    end_date: date
    cover_title: str
    cover_subtitle: str | None = None
    cover_layout: str = "centered"
    introduction: str | None = None
    theme: JournalTheme
    cover_photo_memory_id: str | None = None
    cover_photo_url: str | None = None
    story_id: str | None = None
    narrative_text: str | None = None
    chapters: list[JournalChapterItem] = Field(default_factory=list)
    total_chapters: int = 0
    total_photos: int = 0
    status: JournalStatus
    created_at: datetime
    updated_at: datetime
