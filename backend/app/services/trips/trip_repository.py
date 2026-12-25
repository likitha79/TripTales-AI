"""MongoDB repository helpers for the `trips` collection."""

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.database import Database

from app.models.trip import TRIPS_COLLECTION, TripDocument

logger = logging.getLogger(__name__)

TRIPS_USER_START_DATE_INDEX_NAME = "idx_trips_user_start_date"


def ensure_trip_indexes(database: Database[dict[str, Any]]) -> str:
    """Create the compound index on (user_id, start_date DESC) for `trips`."""
    collection = database[TRIPS_COLLECTION]
    index_name = collection.create_index(
        [("user_id", ASCENDING), ("start_date", DESCENDING)],
        name=TRIPS_USER_START_DATE_INDEX_NAME,
    )
    logger.info("Ensured index '%s' on '%s'.", index_name, TRIPS_COLLECTION)
    return index_name


class TripRepository:
    """Data access layer for trip documents using the shared MongoDB database."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[TRIPS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on the `trips` collection."""
        ensure_trip_indexes(self.database)

    def create(self, trip: TripDocument) -> TripDocument:
        """Insert a new trip document and return it with its assigned ID."""
        document = trip.to_mongo_dict()
        result = self.collection.insert_one(document)
        stored = dict(document)
        stored["_id"] = result.inserted_id
        return TripDocument.from_mongo_doc(stored)

    def list_by_user(self, user_id: str) -> list[TripDocument]:
        """Return all trips owned by `user_id`, sorted by start_date newest first."""
        if not ObjectId.is_valid(user_id):
            return []
        cursor = self.collection.find({"user_id": ObjectId(user_id)}).sort(
            [("start_date", DESCENDING), ("created_at", DESCENDING)]
        )
        return [TripDocument.from_mongo_doc(doc) for doc in cursor]

    def find_by_id(self, trip_id: str) -> TripDocument | None:
        """Find a trip document by stringified MongoDB ObjectId."""
        if not ObjectId.is_valid(trip_id):
            return None
        doc = self.collection.find_one({"_id": ObjectId(trip_id)})
        if doc is None:
            return None
        return TripDocument.from_mongo_doc(doc)

    def update_by_id(
        self,
        trip_id: str,
        user_id: str,
        updates: dict[str, Any],
    ) -> TripDocument | None:
        """Atomically update a trip matching both `_id` and `user_id`."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return None
        doc = self.collection.find_one_and_update(
            {"_id": ObjectId(trip_id), "user_id": ObjectId(user_id)},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return TripDocument.from_mongo_doc(doc)

    def delete_by_id(self, trip_id: str, user_id: str) -> bool:
        """Atomically delete a trip matching both `_id` and `user_id`."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return False
        result = self.collection.delete_one(
            {"_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        )
        return result.deleted_count > 0
