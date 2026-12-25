"""MongoDB document model for memory location records."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from bson import ObjectId

MEMORY_LOCATIONS_COLLECTION = "memory_locations"


class LocationSource(str, Enum):
    """Origin of a memory's location information."""

    EXIF_GPS = "exif_gps"
    MANUAL = "manual"
    AI_SUGGESTION = "ai_suggestion"


class VerificationStatus(str, Enum):
    """Verification level of a memory's location."""

    VERIFIED = "verified"
    USER_CONFIRMED = "user_confirmed"
    UNVERIFIED = "unverified"


def _ensure_utc(value: datetime) -> datetime:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(slots=True)
class MemoryLocationDocument:
    """Domain representation of a memory location record in `memory_locations`."""

    memory_id: str
    trip_id: str
    user_id: str
    location_source: LocationSource
    verification_status: VerificationStatus
    created_at: datetime
    updated_at: datetime
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None
    location_name: str | None = None
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize location fields for MongoDB persistence."""
        return {
            "memory_id": ObjectId(self.memory_id),
            "trip_id": ObjectId(self.trip_id),
            "user_id": ObjectId(self.user_id),
            "latitude": self.latitude,
            "longitude": self.longitude,
            "altitude": self.altitude,
            "location_name": self.location_name,
            "location_source": self.location_source.value,
            "verification_status": self.verification_status.value,
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "MemoryLocationDocument":
        """Construct a MemoryLocationDocument from a raw MongoDB document."""
        return cls(
            id=str(doc["_id"]),
            memory_id=str(doc["memory_id"]),
            trip_id=str(doc["trip_id"]),
            user_id=str(doc["user_id"]),
            latitude=doc.get("latitude"),
            longitude=doc.get("longitude"),
            altitude=doc.get("altitude"),
            location_name=doc.get("location_name"),
            location_source=LocationSource(doc["location_source"]),
            verification_status=VerificationStatus(doc["verification_status"]),
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
