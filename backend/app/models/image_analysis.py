"""MongoDB document model for AI-based image understanding results."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from bson import ObjectId

IMAGE_ANALYSES_COLLECTION = "image_analyses"


class AnalysisStatus(str, Enum):
    """Lifecycle states for photo AI analysis."""

    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


def _ensure_utc(value: datetime | None) -> datetime | None:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(slots=True)
class ImageAnalysisDocument:
    """Domain representation of an AI image analysis stored in `image_analyses`."""

    memory_id: str
    trip_id: str
    user_id: str
    status: AnalysisStatus
    model: str
    attempt_count: int
    created_at: datetime
    updated_at: datetime
    analyzed_at: datetime | None = None
    result: dict[str, Any] | None = None
    error_message: str | None = None
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize analysis fields for MongoDB persistence."""
        return {
            "memory_id": ObjectId(self.memory_id),
            "trip_id": ObjectId(self.trip_id),
            "user_id": ObjectId(self.user_id),
            "status": self.status.value,
            "model": self.model,
            "attempt_count": self.attempt_count,
            "result": self.result,
            "error_message": self.error_message,
            "analyzed_at": _ensure_utc(self.analyzed_at),
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "ImageAnalysisDocument":
        """Construct an ImageAnalysisDocument from a raw MongoDB document."""
        created_at = _ensure_utc(doc["created_at"])
        updated_at = _ensure_utc(doc["updated_at"])
        if created_at is None or updated_at is None:
            raise ValueError("ImageAnalysis document is missing timestamps.")
        return cls(
            id=str(doc["_id"]),
            memory_id=str(doc["memory_id"]),
            trip_id=str(doc["trip_id"]),
            user_id=str(doc["user_id"]),
            status=AnalysisStatus(doc["status"]),
            model=doc["model"],
            attempt_count=int(doc.get("attempt_count", 1)),
            result=dict(doc["result"]) if doc.get("result") is not None else None,
            error_message=doc.get("error_message"),
            analyzed_at=_ensure_utc(doc.get("analyzed_at")),
            created_at=created_at,
            updated_at=updated_at,
        )
