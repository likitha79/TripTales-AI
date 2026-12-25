"""MongoDB document model for Smart Memory Highlights."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from bson import ObjectId

TRIP_HIGHLIGHTS_COLLECTION = "trip_highlights"


class RecommendationStatus(str, Enum):
    """System recommendation state for a photo memory."""

    RECOMMENDED = "recommended"
    CANDIDATE = "candidate"


class UserSelectionStatus(str, Enum):
    """User decision state preserved across highlight regenerations."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    REPLACED = "replaced"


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
class HighlightDocument:
    """Domain representation of a photo highlight stored in `trip_highlights`."""

    user_id: str
    trip_id: str
    memory_id: str
    day_number: int
    travel_date: date
    quality_score: float
    scene_importance_score: float
    diversity_score: float
    metadata_score: float
    final_score: float
    quality_breakdown: dict[str, Any]
    reasons: list[str]
    recommendation_status: RecommendationStatus
    user_selection_status: UserSelectionStatus
    generated_at: datetime
    updated_at: datetime
    replaced_by_memory_id: str | None = None
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize highlight fields for MongoDB persistence."""
        return {
            "user_id": ObjectId(self.user_id),
            "trip_id": ObjectId(self.trip_id),
            "memory_id": ObjectId(self.memory_id),
            "day_number": self.day_number,
            "travel_date": self.travel_date.isoformat(),
            "quality_score": round(self.quality_score, 2),
            "scene_importance_score": round(self.scene_importance_score, 2),
            "diversity_score": round(self.diversity_score, 2),
            "metadata_score": round(self.metadata_score, 2),
            "final_score": round(self.final_score, 2),
            "quality_breakdown": dict(self.quality_breakdown),
            "reasons": list(self.reasons),
            "recommendation_status": self.recommendation_status.value,
            "user_selection_status": self.user_selection_status.value,
            "replaced_by_memory_id": (
                ObjectId(self.replaced_by_memory_id) if self.replaced_by_memory_id else None
            ),
            "generated_at": _ensure_utc(self.generated_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "HighlightDocument":
        """Construct a HighlightDocument from a raw MongoDB document."""
        replaced_by = doc.get("replaced_by_memory_id")
        return cls(
            id=str(doc["_id"]),
            user_id=str(doc["user_id"]),
            trip_id=str(doc["trip_id"]),
            memory_id=str(doc["memory_id"]),
            day_number=int(doc["day_number"]),
            travel_date=_parse_date(doc["travel_date"]),
            quality_score=float(doc.get("quality_score", 0.0)),
            scene_importance_score=float(doc.get("scene_importance_score", 0.0)),
            diversity_score=float(doc.get("diversity_score", 0.0)),
            metadata_score=float(doc.get("metadata_score", 0.0)),
            final_score=float(doc.get("final_score", 0.0)),
            quality_breakdown=dict(doc.get("quality_breakdown") or {}),
            reasons=list(doc.get("reasons") or []),
            recommendation_status=RecommendationStatus(doc["recommendation_status"]),
            user_selection_status=UserSelectionStatus(doc["user_selection_status"]),
            replaced_by_memory_id=str(replaced_by) if replaced_by is not None else None,
            generated_at=_ensure_utc(doc["generated_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
