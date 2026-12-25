"""MongoDB document models for People Albums (`trip_person_groups` and `trip_face_records`)."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from bson import ObjectId
from pydantic import BaseModel, Field

TRIP_PERSON_GROUPS_COLLECTION = "trip_person_groups"
TRIP_FACE_RECORDS_COLLECTION = "trip_face_records"


class FaceStatus(str, Enum):
    """Assignment status for a detected face in a trip photograph."""

    GROUPED = "grouped"
    UNGROUPED = "ungrouped"
    EXCLUDED = "excluded"


class PersonGroupDocument(BaseModel):
    """Represents a recurring person group scoped to a single trip and user."""

    id: str | None = None
    trip_id: str
    user_id: str
    name: str = Field(..., min_length=1, max_length=120)
    is_user_renamed: bool = False
    representative_face_id: str | None = None
    photo_count: int = Field(default=0, ge=0)
    face_count: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize into a MongoDB document."""
        return {
            "trip_id": ObjectId(self.trip_id),
            "user_id": ObjectId(self.user_id),
            "name": self.name,
            "is_user_renamed": self.is_user_renamed,
            "representative_face_id": (
                ObjectId(self.representative_face_id) if self.representative_face_id else None
            ),
            "photo_count": self.photo_count,
            "face_count": self.face_count,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_mongo_doc(cls, doc: dict[str, Any]) -> "PersonGroupDocument":
        """Construct a PersonGroupDocument from a MongoDB record."""
        rep = doc.get("representative_face_id")
        return cls(
            id=str(doc["_id"]) if doc.get("_id") is not None else None,
            trip_id=str(doc["trip_id"]),
            user_id=str(doc["user_id"]),
            name=str(doc["name"]),
            is_user_renamed=bool(doc.get("is_user_renamed", False)),
            representative_face_id=str(rep) if rep is not None else None,
            photo_count=int(doc.get("photo_count", 0)),
            face_count=int(doc.get("face_count", 0)),
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        )


class FaceRecordDocument(BaseModel):
    """Represents a single detected face crop & local embedding inside a trip photo."""

    id: str | None = None
    trip_id: str
    user_id: str
    memory_id: str
    group_id: str | None = None
    status: FaceStatus = FaceStatus.UNGROUPED
    bbox: list[float] = Field(default_factory=list)
    det_score: float = Field(default=0.0, ge=0.0, le=1.0)
    embedding: list[float] = Field(default_factory=list)
    crop_storage_path: str | None = None
    manual_override: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize into a MongoDB document."""
        return {
            "trip_id": ObjectId(self.trip_id),
            "user_id": ObjectId(self.user_id),
            "memory_id": ObjectId(self.memory_id),
            "group_id": ObjectId(self.group_id) if self.group_id else None,
            "status": self.status.value,
            "bbox": self.bbox,
            "det_score": self.det_score,
            "embedding": self.embedding,
            "crop_storage_path": self.crop_storage_path,
            "manual_override": self.manual_override,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_mongo_doc(cls, doc: dict[str, Any]) -> "FaceRecordDocument":
        """Construct a FaceRecordDocument from a MongoDB record."""
        gid = doc.get("group_id")
        return cls(
            id=str(doc["_id"]) if doc.get("_id") is not None else None,
            trip_id=str(doc["trip_id"]),
            user_id=str(doc["user_id"]),
            memory_id=str(doc["memory_id"]),
            group_id=str(gid) if gid is not None else None,
            status=FaceStatus(doc.get("status", FaceStatus.UNGROUPED.value)),
            bbox=[float(v) for v in doc.get("bbox", [])],
            det_score=float(doc.get("det_score", 0.0)),
            embedding=[float(v) for v in doc.get("embedding", [])],
            crop_storage_path=doc.get("crop_storage_path"),
            manual_override=bool(doc.get("manual_override", False)),
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        )
