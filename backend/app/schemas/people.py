"""Pydantic schemas for People Albums endpoints."""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.people import FaceStatus
from app.schemas.memory import MemoryResponse


class FaceCropResponse(BaseModel):
    """Public representation of a detected face crop (never exposes raw embeddings or disk paths)."""

    id: str
    memory_id: str
    group_id: str | None = None
    status: FaceStatus
    bbox: list[float] = Field(default_factory=list)
    det_score: float
    thumbnail_url: str | None = None
    manual_override: bool = False


class PersonGroupSummary(BaseModel):
    """Summary card for a single Person album."""

    id: str
    trip_id: str
    name: str
    is_user_renamed: bool = False
    representative_face_id: str | None = None
    thumbnail_url: str | None = None
    photo_count: int = 0
    face_count: int = 0
    created_at: datetime
    updated_at: datetime


class PeopleAlbumsOverviewResponse(BaseModel):
    """Overview of People albums and ungrouped faces for a trip."""

    trip_id: str
    enabled: bool = True
    groups: list[PersonGroupSummary] = Field(default_factory=list)
    ungrouped_faces: list[FaceCropResponse] = Field(default_factory=list)
    total_photos_scanned: int = 0
    total_faces_detected: int = 0


class PersonAlbumDetailResponse(BaseModel):
    """Detailed view of a single Person album with all matching trip photographs."""

    group: PersonGroupSummary
    photos: list[MemoryResponse] = Field(default_factory=list)
    faces: list[FaceCropResponse] = Field(default_factory=list)


class PersonRenameRequest(BaseModel):
    """Rename a Person album."""

    name: str = Field(..., min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Person name cannot be blank.")
        return cleaned


class PersonMergeRequest(BaseModel):
    """Merge source_group_id into target_group_id."""

    source_group_id: str = Field(..., min_length=1)
    target_group_id: str = Field(..., min_length=1)


class FaceSeparateRequest(BaseModel):
    """Move a face to a new Person group or an existing target_group_id."""

    target_group_id: str | None = None
    new_name: str | None = Field(default=None, max_length=120)


class FaceExcludeRequest(BaseModel):
    """Exclude a face (or all faces of its photo) from People albums."""

    exclude_entire_photo: bool = False


class PeoplePrivacyRequest(BaseModel):
    """Enable or disable People grouping (disabling deletes stored face data for the trip)."""

    enabled: bool


class PeopleScanRequest(BaseModel):
    """Trigger face detection & clustering for unscanned trip photos."""

    rescan: bool = False
