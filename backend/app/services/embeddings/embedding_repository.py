"""MongoDB repository helpers for the `memory_embeddings` collection."""

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, ReturnDocument
from pymongo.database import Database

from app.models.embedding import MEMORY_EMBEDDINGS_COLLECTION, MemoryEmbeddingDocument

logger = logging.getLogger(__name__)

MEMORY_EMBEDDINGS_MEMORY_UNIQUE_INDEX_NAME = "idx_memory_embeddings_memory_unique"
MEMORY_EMBEDDINGS_VECTOR_UNIQUE_INDEX_NAME = "idx_memory_embeddings_vector_unique"
MEMORY_EMBEDDINGS_TRIP_USER_INDEX_NAME = "idx_memory_embeddings_trip_user"


def ensure_embedding_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes supporting unique memory/vector IDs and trip ownership lookups."""
    collection = database[MEMORY_EMBEDDINGS_COLLECTION]
    idx_memory = collection.create_index(
        [("memory_id", ASCENDING)],
        unique=True,
        name=MEMORY_EMBEDDINGS_MEMORY_UNIQUE_INDEX_NAME,
    )
    idx_vector = collection.create_index(
        [("vector_id", ASCENDING)],
        unique=True,
        name=MEMORY_EMBEDDINGS_VECTOR_UNIQUE_INDEX_NAME,
    )
    idx_trip_user = collection.create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING)],
        name=MEMORY_EMBEDDINGS_TRIP_USER_INDEX_NAME,
    )
    logger.info(
        "Ensured indexes '%s', '%s', '%s' on '%s'.",
        idx_memory,
        idx_vector,
        idx_trip_user,
        MEMORY_EMBEDDINGS_COLLECTION,
    )
    return [idx_memory, idx_vector, idx_trip_user]


class EmbeddingRepository:
    """Data access layer for `memory_embeddings` metadata synchronized with FAISS."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[MEMORY_EMBEDDINGS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on `memory_embeddings`."""
        ensure_embedding_indexes(self.database)

    def upsert_embedding(self, record: MemoryEmbeddingDocument) -> MemoryEmbeddingDocument:
        """Insert or update embedding metadata for a memory."""
        payload = record.to_mongo_dict()
        created_at = payload.pop("created_at")
        doc = self.collection.find_one_and_update(
            {
                "memory_id": ObjectId(record.memory_id),
                "trip_id": ObjectId(record.trip_id),
                "user_id": ObjectId(record.user_id),
            },
            {
                "$set": payload,
                "$setOnInsert": {"created_at": created_at},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return MemoryEmbeddingDocument.from_mongo_doc(doc)

    def find_by_memory_id(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> MemoryEmbeddingDocument | None:
        """Find embedding metadata for a specific owned memory."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(memory_id)
            and ObjectId.is_valid(user_id)
        ):
            return None
        doc = self.collection.find_one(
            {
                "memory_id": ObjectId(memory_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        if doc is None:
            return None
        return MemoryEmbeddingDocument.from_mongo_doc(doc)

    def list_by_trip(
        self,
        trip_id: str,
        user_id: str,
    ) -> list[MemoryEmbeddingDocument]:
        """List all embedding metadata records for an owned trip."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        cursor = self.collection.find(
            {
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return [MemoryEmbeddingDocument.from_mongo_doc(doc) for doc in cursor]

    def list_all(self) -> list[MemoryEmbeddingDocument]:
        """List all stored embedding metadata records across trips for global FAISS rebuild."""
        cursor = self.collection.find({})
        return [MemoryEmbeddingDocument.from_mongo_doc(doc) for doc in cursor]

    def delete_by_memory_id(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> bool:
        """Delete embedding metadata for a specific owned memory."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(memory_id)
            and ObjectId.is_valid(user_id)
        ):
            return False
        result = self.collection.delete_one(
            {
                "memory_id": ObjectId(memory_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return result.deleted_count > 0
