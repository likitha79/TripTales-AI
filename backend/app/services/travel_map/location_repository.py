"""MongoDB repository helpers for the `memory_locations` collection."""

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, ReturnDocument
from pymongo.database import Database

from app.models.location import MEMORY_LOCATIONS_COLLECTION, MemoryLocationDocument

logger = logging.getLogger(__name__)

MEMORY_LOCATIONS_MEMORY_UNIQUE_INDEX_NAME = "idx_memory_locations_memory_unique"
MEMORY_LOCATIONS_TRIP_USER_INDEX_NAME = "idx_memory_locations_trip_user"


def ensure_location_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes supporting unique per-memory locations and trip ownership lookups."""
    collection = database[MEMORY_LOCATIONS_COLLECTION]
    idx_memory = collection.create_index(
        [("memory_id", ASCENDING)],
        unique=True,
        name=MEMORY_LOCATIONS_MEMORY_UNIQUE_INDEX_NAME,
    )
    idx_trip_user = collection.create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING)],
        name=MEMORY_LOCATIONS_TRIP_USER_INDEX_NAME,
    )
    logger.info(
        "Ensured indexes '%s', '%s' on '%s'.",
        idx_memory,
        idx_trip_user,
        MEMORY_LOCATIONS_COLLECTION,
    )
    return [idx_memory, idx_trip_user]


class LocationRepository:
    """Data access layer for manual/persisted memory location records."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[MEMORY_LOCATIONS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on `memory_locations`."""
        ensure_location_indexes(self.database)

    def find_by_memory_id(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> MemoryLocationDocument | None:
        """Find a persisted location override for a memory."""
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
        return MemoryLocationDocument.from_mongo_doc(doc)

    def list_by_trip(
        self,
        trip_id: str,
        user_id: str,
    ) -> list[MemoryLocationDocument]:
        """List all persisted location records for a trip and user."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        cursor = self.collection.find(
            {
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return [MemoryLocationDocument.from_mongo_doc(doc) for doc in cursor]

    def upsert_location(self, location: MemoryLocationDocument) -> MemoryLocationDocument:
        """Idempotently insert or update a memory's location record."""
        payload = location.to_mongo_dict()
        created_at = payload.pop("created_at")
        doc = self.collection.find_one_and_update(
            {
                "memory_id": ObjectId(location.memory_id),
                "trip_id": ObjectId(location.trip_id),
                "user_id": ObjectId(location.user_id),
            },
            {
                "$set": payload,
                "$setOnInsert": {"created_at": created_at},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return MemoryLocationDocument.from_mongo_doc(doc)

    def delete_by_memory_id(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> bool:
        """Delete a manually maintained location override without touching media or EXIF."""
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
