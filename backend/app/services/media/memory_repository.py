"""MongoDB repository helpers for the `memories` collection."""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.database import Database

from app.models.memory import MEMORIES_COLLECTION, MemoryDocument, MemoryType

logger = logging.getLogger(__name__)

MEMORIES_TRIP_CREATED_INDEX_NAME = "idx_memories_trip_created"
MEMORIES_TRIP_TYPE_CREATED_INDEX_NAME = "idx_memories_trip_type_created"


def ensure_memory_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes supporting trip memory listing and type filtering."""
    collection = database[MEMORIES_COLLECTION]
    idx_all = collection.create_index(
        [("trip_id", ASCENDING), ("created_at", DESCENDING)],
        name=MEMORIES_TRIP_CREATED_INDEX_NAME,
    )
    idx_type = collection.create_index(
        [("trip_id", ASCENDING), ("memory_type", ASCENDING), ("created_at", DESCENDING)],
        name=MEMORIES_TRIP_TYPE_CREATED_INDEX_NAME,
    )
    logger.info("Ensured indexes '%s', '%s' on '%s'.", idx_all, idx_type, MEMORIES_COLLECTION)
    return [idx_all, idx_type]


class MemoryRepository:
    """Data access layer for memory documents using the shared MongoDB database."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[MEMORIES_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on the `memories` collection."""
        ensure_memory_indexes(self.database)

    def find_by_id(self, memory_id: str) -> MemoryDocument | None:
        """Find a memory document by stringified MongoDB ObjectId."""
        if not ObjectId.is_valid(memory_id):
            return None
        doc = self.collection.find_one({"_id": ObjectId(memory_id)})
        if doc is None:
            return None
        return MemoryDocument.from_mongo_doc(doc)

    def create(self, memory: MemoryDocument) -> MemoryDocument:
        """Insert a new memory document and return it with its assigned ID."""
        document = memory.to_mongo_dict()
        result = self.collection.insert_one(document)
        stored = dict(document)
        stored["_id"] = result.inserted_id
        return MemoryDocument.from_mongo_doc(stored)

    def delete_by_id(self, memory_id: str) -> bool:
        """Delete a memory document by ID (used for rollback on failed multi-uploads)."""
        if not ObjectId.is_valid(memory_id):
            return False
        result = self.collection.delete_one({"_id": ObjectId(memory_id)})
        return result.deleted_count > 0

    def list_by_trip(
        self,
        trip_id: str,
        user_id: str,
        memory_type: MemoryType | None = None,
    ) -> list[MemoryDocument]:
        """List memories for a specific trip and user, optionally filtered by type."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        query: dict[str, Any] = {
            "trip_id": ObjectId(trip_id),
            "user_id": ObjectId(user_id),
        }
        if memory_type is not None:
            query["memory_type"] = memory_type.value
        cursor = self.collection.find(query).sort([("created_at", DESCENDING)])
        return [MemoryDocument.from_mongo_doc(doc) for doc in cursor]

    def update_note(
        self,
        memory_id: str,
        trip_id: str,
        user_id: str,
        note_text: str | None,
        title: str | None = None,
        update_title: bool = False,
    ) -> MemoryDocument | None:
        """Update the attached note_text (and optionally title) on an owned memory."""
        if (
            not ObjectId.is_valid(memory_id)
            or not ObjectId.is_valid(trip_id)
            or not ObjectId.is_valid(user_id)
        ):
            return None
        updates: dict[str, Any] = {
            "note_text": note_text,
            "updated_at": datetime.now(timezone.utc),
        }
        if update_title:
            updates["title"] = title
        doc = self.collection.find_one_and_update(
            {
                "_id": ObjectId(memory_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            },
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return MemoryDocument.from_mongo_doc(doc)
