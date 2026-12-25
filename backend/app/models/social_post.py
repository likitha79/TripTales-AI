"""MongoDB document model for saved photo-based social media posts."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId

SOCIAL_POSTS_COLLECTION = "social_posts"


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(slots=True)
class SocialPostDocument:
    """Persisted photo-based social media post in `social_posts`."""

    user_id: str
    trip_id: str
    memory_id: str
    theme: str
    platform: str
    creative_titles: list[str] = field(default_factory=list)
    captions: list[str] = field(default_factory=list)
    hashtags: list[str] = field(default_factory=list)
    quotes: list[str] = field(default_factory=list)
    photo_description: str = ""
    photo_filename: str | None = None
    photo_date: str | None = None
    photo_location: str | None = None
    trip_title: str | None = None
    model: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        return {
            "user_id": ObjectId(self.user_id),
            "trip_id": ObjectId(self.trip_id),
            "memory_id": ObjectId(self.memory_id) if ObjectId.is_valid(self.memory_id) else self.memory_id,
            "theme": self.theme,
            "platform": self.platform,
            "creative_titles": list(self.creative_titles),
            "captions": list(self.captions),
            "hashtags": list(self.hashtags),
            "quotes": list(self.quotes),
            "photo_description": self.photo_description,
            "photo_filename": self.photo_filename,
            "photo_date": self.photo_date,
            "photo_location": self.photo_location,
            "trip_title": self.trip_title,
            "model": self.model,
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: dict[str, Any]) -> "SocialPostDocument":
        return cls(
            id=str(doc["_id"]),
            user_id=str(doc["user_id"]),
            trip_id=str(doc["trip_id"]),
            memory_id=str(doc["memory_id"]),
            theme=str(doc.get("theme") or "cinematic"),
            platform=str(doc.get("platform") or "instagram"),
            creative_titles=list(doc.get("creative_titles") or []),
            captions=list(doc.get("captions") or []),
            hashtags=list(doc.get("hashtags") or []),
            quotes=list(doc.get("quotes") or []),
            photo_description=str(doc.get("photo_description") or ""),
            photo_filename=doc.get("photo_filename"),
            photo_date=doc.get("photo_date"),
            photo_location=doc.get("photo_location"),
            trip_title=doc.get("trip_title"),
            model=str(doc.get("model") or ""),
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
