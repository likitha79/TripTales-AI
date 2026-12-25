"""MongoDB document model for trip memory organization results."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId

TRIP_ORGANIZATIONS_COLLECTION = "trip_organizations"


def _ensure_utc(value: datetime) -> datetime:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(slots=True)
class TripOrganizationDocument:
    """Domain representation of organized trip memories in `trip_organizations`."""

    trip_id: str
    user_id: str
    memory_count: int
    generated_at: datetime
    updated_at: datetime
    timeline: list[dict[str, Any]] = field(default_factory=list)
    location_groups: list[dict[str, Any]] = field(default_factory=list)
    category_groups: list[dict[str, Any]] = field(default_factory=list)
    albums: list[dict[str, Any]] = field(default_factory=list)
    duplicates: dict[str, Any] = field(default_factory=dict)
    daily_summaries: list[dict[str, Any]] = field(default_factory=list)
    creative_kit: dict[str, Any] | None = None
    presentation: dict[str, Any] | None = None
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize organization fields for MongoDB persistence."""
        return {
            "trip_id": ObjectId(self.trip_id),
            "user_id": ObjectId(self.user_id),
            "memory_count": self.memory_count,
            "timeline": self.timeline,
            "location_groups": self.location_groups,
            "category_groups": self.category_groups,
            "albums": self.albums,
            "duplicates": self.duplicates,
            "daily_summaries": self.daily_summaries,
            "creative_kit": self.creative_kit,
            "presentation": self.presentation,
            "generated_at": _ensure_utc(self.generated_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "TripOrganizationDocument":
        """Construct a TripOrganizationDocument from a raw MongoDB document."""
        return cls(
            id=str(doc["_id"]),
            trip_id=str(doc["trip_id"]),
            user_id=str(doc["user_id"]),
            memory_count=int(doc.get("memory_count", 0)),
            timeline=list(doc.get("timeline") or []),
            location_groups=list(doc.get("location_groups") or []),
            category_groups=list(doc.get("category_groups") or []),
            albums=list(doc.get("albums") or []),
            duplicates=dict(doc.get("duplicates") or {}),
            daily_summaries=list(doc.get("daily_summaries") or []),
            creative_kit=dict(doc["creative_kit"]) if isinstance(doc.get("creative_kit"), dict) else None,
            presentation=dict(doc["presentation"]) if isinstance(doc.get("presentation"), dict) else None,
            generated_at=_ensure_utc(doc["generated_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
