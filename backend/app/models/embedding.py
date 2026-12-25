"""MongoDB document model for memory text embeddings synchronized with FAISS."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId

MEMORY_EMBEDDINGS_COLLECTION = "memory_embeddings"


def _ensure_utc(value: datetime) -> datetime:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(slots=True)
class MemoryEmbeddingDocument:
    """Metadata record linking a MongoDB memory to its FAISS vector ID."""

    memory_id: str
    trip_id: str
    user_id: str
    vector_id: int
    model_name: str
    dimension: int
    text_hash: str
    indexed_text: str
    created_at: datetime
    updated_at: datetime
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize embedding metadata for MongoDB persistence."""
        return {
            "memory_id": ObjectId(self.memory_id),
            "trip_id": ObjectId(self.trip_id),
            "user_id": ObjectId(self.user_id),
            "vector_id": self.vector_id,
            "model_name": self.model_name,
            "dimension": self.dimension,
            "text_hash": self.text_hash,
            "indexed_text": self.indexed_text,
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "MemoryEmbeddingDocument":
        """Construct a MemoryEmbeddingDocument from a raw MongoDB document."""
        return cls(
            id=str(doc["_id"]),
            memory_id=str(doc["memory_id"]),
            trip_id=str(doc["trip_id"]),
            user_id=str(doc["user_id"]),
            vector_id=int(doc["vector_id"]),
            model_name=str(doc["model_name"]),
            dimension=int(doc["dimension"]),
            text_hash=str(doc["text_hash"]),
            indexed_text=str(doc["indexed_text"]),
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
