"""MongoDB document model for Digital Travel Journals."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from bson import ObjectId

TRAVEL_JOURNALS_COLLECTION = "travel_journals"


class JournalTheme(str, Enum):
    """Visual themes supported for digital journal preview and PDF export."""

    MINIMAL = "minimal"
    CLASSIC = "classic"
    ADVENTURE = "adventure"
    ELEGANT = "elegant"


class JournalStatus(str, Enum):
    """Lifecycle status of a digital travel journal."""

    DRAFT = "draft"
    READY = "ready"


def _ensure_utc(value: datetime) -> datetime:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_date(value: date | datetime | str) -> date:
    """Convert stored ISO date strings (or date/datetime objects) into a `date`."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


@dataclass(slots=True)
class TravelJournalDocument:
    """Domain representation of a customizable digital travel journal in `travel_journals`."""

    user_id: str
    trip_id: str
    trip_title: str
    destination: str
    start_date: date
    end_date: date
    cover_title: str
    theme: JournalTheme
    status: JournalStatus
    created_at: datetime
    updated_at: datetime
    cover_subtitle: str | None = None
    cover_layout: str = "centered"
    introduction: str | None = None
    cover_photo_memory_id: str | None = None
    story_id: str | None = None
    narrative_text: str | None = None
    chapters: list[dict[str, Any]] = field(default_factory=list)
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize journal fields for MongoDB persistence."""
        return {
            "user_id": ObjectId(self.user_id),
            "trip_id": ObjectId(self.trip_id),
            "trip_title": self.trip_title,
            "destination": self.destination,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "cover_title": self.cover_title,
            "cover_subtitle": self.cover_subtitle,
            "cover_layout": self.cover_layout,
            "introduction": self.introduction,
            "theme": self.theme.value,
            "cover_photo_memory_id": (
                ObjectId(self.cover_photo_memory_id) if self.cover_photo_memory_id else None
            ),
            "story_id": ObjectId(self.story_id) if self.story_id else None,
            "narrative_text": self.narrative_text,
            "chapters": [dict(ch) for ch in self.chapters],
            "status": self.status.value,
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "TravelJournalDocument":
        """Construct a TravelJournalDocument from a raw MongoDB document."""
        cover_id = doc.get("cover_photo_memory_id")
        story_id = doc.get("story_id")
        return cls(
            id=str(doc["_id"]),
            user_id=str(doc["user_id"]),
            trip_id=str(doc["trip_id"]),
            trip_title=str(doc["trip_title"]),
            destination=str(doc["destination"]),
            start_date=_parse_date(doc["start_date"]),
            end_date=_parse_date(doc["end_date"]),
            cover_title=str(doc["cover_title"]),
            cover_subtitle=doc.get("cover_subtitle"),
            cover_layout=str(doc.get("cover_layout") or "centered"),
            introduction=doc.get("introduction"),
            theme=JournalTheme(doc["theme"]),
            cover_photo_memory_id=str(cover_id) if cover_id is not None else None,
            story_id=str(story_id) if story_id is not None else None,
            narrative_text=doc.get("narrative_text"),
            chapters=[dict(ch) for ch in (doc.get("chapters") or [])],
            status=JournalStatus(doc["status"]),
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
