"""Memory document model for photos, videos, and travel notes."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from bson import ObjectId

MEMORIES_COLLECTION = "memories"


class MemoryType(str, Enum):
    """Supported multimodal memory types."""

    PHOTO = "photo"
    VIDEO = "video"
    NOTE = "note"


def _ensure_utc(value: datetime) -> datetime:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_optional_date(value: Any) -> date | None:
    """Parse an optional ISO date string, date, or datetime from MongoDB."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        return date.fromisoformat(value.strip()[:10])
    return None


@dataclass(slots=True)
class MemoryDocument:
    """Domain representation of a memory stored in the MongoDB `memories` collection."""

    trip_id: str
    user_id: str
    memory_type: MemoryType
    created_at: datetime
    updated_at: datetime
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
    metadata: dict[str, Any] = field(default_factory=dict)
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize memory fields for insertion into MongoDB using ObjectIds."""
        return {
            "trip_id": ObjectId(self.trip_id),
            "user_id": ObjectId(self.user_id),
            "memory_type": self.memory_type.value,
            "original_filename": self.original_filename,
            "content_type": self.content_type,
            "file_size_bytes": self.file_size_bytes,
            "storage_path": self.storage_path,
            "cloudinary_url": self.cloudinary_url,
            "cloudinary_public_id": self.cloudinary_public_id,
            "storage_provider": self.storage_provider,
            "title": self.title,
            "note_text": self.note_text,
            "caption": self.caption,
            "trip_day_number": self.trip_day_number,
            "trip_day_date": (
                self.trip_day_date.isoformat() if self.trip_day_date is not None else None
            ),
            "metadata": self.metadata,
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "MemoryDocument":
        """Construct a MemoryDocument from a raw MongoDB document."""
        return cls(
            id=str(doc["_id"]),
            trip_id=str(doc["trip_id"]),
            user_id=str(doc["user_id"]),
            memory_type=MemoryType(doc["memory_type"]),
            original_filename=doc.get("original_filename"),
            content_type=doc.get("content_type"),
            file_size_bytes=doc.get("file_size_bytes"),
            storage_path=doc.get("storage_path"),
            cloudinary_url=doc.get("cloudinary_url"),
            cloudinary_public_id=doc.get("cloudinary_public_id"),
            storage_provider=doc.get("storage_provider") or ("cloudinary" if doc.get("cloudinary_url") else "local"),
            title=doc.get("title"),
            note_text=doc.get("note_text"),
            caption=doc.get("caption"),
            trip_day_number=doc.get("trip_day_number"),
            trip_day_date=_parse_optional_date(doc.get("trip_day_date")),
            metadata=dict(doc.get("metadata") or {}),
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
