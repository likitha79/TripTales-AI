"""MongoDB document model for Generative AI Travel Storytelling."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from bson import ObjectId

TRAVEL_STORIES_COLLECTION = "travel_stories"


class StoryStyle(str, Enum):
    """Supported narrative writing styles for generated travel stories."""

    EMOTIONAL_NOSTALGIC = "emotional_nostalgic"
    ADVENTURE_EXCITING = "adventure_exciting"
    CINEMATIC_DESCRIPTIVE = "cinematic_descriptive"
    SIMPLE_PERSONAL_DIARY = "simple_personal_diary"
    PROFESSIONAL_TRAVEL_BLOG = "professional_travel_blog"
    SOCIAL_MEDIA_SHORT = "social_media_short"


class StoryStatus(str, Enum):
    """Lifecycle status of a travel story version."""

    GENERATED = "generated"
    REVISED = "revised"
    FINAL = "final"
    FAILED = "failed"


def _ensure_utc(value: datetime) -> datetime:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(slots=True)
class TravelStoryDocument:
    """Domain representation of a travel story version stored in `travel_stories`."""

    user_id: str
    trip_id: str
    story_group_id: str
    title: str
    content: str
    writing_style: StoryStyle
    model: str
    version: int
    status: StoryStatus
    is_selected: bool
    created_at: datetime
    updated_at: datetime
    source_memory_ids: list[str] = field(default_factory=list)
    daily_summaries: list[dict[str, Any]] = field(default_factory=list)
    instructions: str | None = None
    parent_story_id: str | None = None
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize story fields for MongoDB persistence."""
        return {
            "user_id": ObjectId(self.user_id),
            "trip_id": ObjectId(self.trip_id),
            "story_group_id": self.story_group_id,
            "title": self.title,
            "content": self.content,
            "writing_style": self.writing_style.value,
            "model": self.model,
            "version": self.version,
            "status": self.status.value,
            "is_selected": self.is_selected,
            "source_memory_ids": list(self.source_memory_ids),
            "daily_summaries": [dict(item) for item in self.daily_summaries],
            "instructions": self.instructions,
            "parent_story_id": (
                ObjectId(self.parent_story_id) if self.parent_story_id else None
            ),
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "TravelStoryDocument":
        """Construct a TravelStoryDocument from a raw MongoDB document."""
        parent_id = doc.get("parent_story_id")
        return cls(
            id=str(doc["_id"]),
            user_id=str(doc["user_id"]),
            trip_id=str(doc["trip_id"]),
            story_group_id=str(doc["story_group_id"]),
            title=str(doc["title"]),
            content=str(doc["content"]),
            writing_style=StoryStyle(doc["writing_style"]),
            model=str(doc.get("model", "")),
            version=int(doc.get("version", 1)),
            status=StoryStatus(doc["status"]),
            is_selected=bool(doc.get("is_selected", False)),
            source_memory_ids=[str(m) for m in (doc.get("source_memory_ids") or [])],
            daily_summaries=[dict(item) for item in (doc.get("daily_summaries") or [])],
            instructions=doc.get("instructions"),
            parent_story_id=str(parent_id) if parent_id is not None else None,
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
