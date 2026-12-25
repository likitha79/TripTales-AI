"""Trip document model for MongoDB persistence."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from bson import ObjectId

TRIPS_COLLECTION = "trips"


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
class TripDocument:
    """Domain representation of a trip stored in the MongoDB `trips` collection."""

    user_id: str
    title: str
    destination: str
    start_date: date
    end_date: date
    description: str
    created_at: datetime
    updated_at: datetime
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize trip fields for insertion into MongoDB using ObjectId for user_id."""
        return {
            "user_id": ObjectId(self.user_id),
            "title": self.title,
            "destination": self.destination,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "description": self.description,
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "TripDocument":
        """Construct a TripDocument from a raw MongoDB document."""
        return cls(
            id=str(doc["_id"]),
            user_id=str(doc["user_id"]),
            title=doc["title"],
            destination=doc["destination"],
            start_date=_parse_date(doc["start_date"]),
            end_date=_parse_date(doc["end_date"]),
            description=doc.get("description", ""),
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
