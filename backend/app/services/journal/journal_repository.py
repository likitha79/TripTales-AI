"""MongoDB repository helpers for the `travel_journals` collection."""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from app.models.journal import (
    TRAVEL_JOURNALS_COLLECTION,
    TravelJournalDocument,
)

logger = logging.getLogger(__name__)

TRAVEL_JOURNALS_TRIP_USER_CREATED_INDEX_NAME = "idx_travel_journals_trip_user_created"


def ensure_journal_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes supporting trip ownership and journal lookup."""
    collection = database[TRAVEL_JOURNALS_COLLECTION]
    idx_trip_user = collection.create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING), ("created_at", DESCENDING)],
        name=TRAVEL_JOURNALS_TRIP_USER_CREATED_INDEX_NAME,
    )
    logger.info(
        "Ensured index '%s' on '%s'.",
        idx_trip_user,
        TRAVEL_JOURNALS_COLLECTION,
    )
    return [idx_trip_user]


class JournalRepository:
    """Data access layer for digital travel journal documents."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[TRAVEL_JOURNALS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on `travel_journals`."""
        ensure_journal_indexes(self.database)

    def insert_journal(self, journal: TravelJournalDocument) -> TravelJournalDocument:
        """Insert a new digital travel journal document."""
        payload = journal.to_mongo_dict()
        result = self.collection.insert_one(payload)
        stored = dict(payload)
        stored["_id"] = result.inserted_id
        return TravelJournalDocument.from_mongo_doc(stored)

    def find_by_id(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
    ) -> TravelJournalDocument | None:
        """Find a single journal owned by the user for a trip."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(journal_id)
            and ObjectId.is_valid(user_id)
        ):
            return None
        doc = self.collection.find_one(
            {
                "_id": ObjectId(journal_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        if doc is None:
            return None
        return TravelJournalDocument.from_mongo_doc(doc)

    def list_by_trip(
        self,
        trip_id: str,
        user_id: str,
    ) -> list[TravelJournalDocument]:
        """List all journals for an owned trip, newest first."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        cursor = self.collection.find(
            {
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        ).sort([("created_at", DESCENDING)])
        return [TravelJournalDocument.from_mongo_doc(doc) for doc in cursor]

    def update_journal(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
        updates: dict[str, Any],
    ) -> TravelJournalDocument | None:
        """Update a digital travel journal owned by the user."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(journal_id)
            and ObjectId.is_valid(user_id)
        ):
            return None
        updates_with_ts = dict(updates)
        updates_with_ts["updated_at"] = datetime.now(timezone.utc)
        self.collection.update_one(
            {
                "_id": ObjectId(journal_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            },
            {"$set": updates_with_ts},
        )
        return self.find_by_id(trip_id, journal_id, user_id)

    def delete_by_id(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
    ) -> bool:
        """Delete a digital travel journal owned by the user."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(journal_id)
            and ObjectId.is_valid(user_id)
        ):
            return False
        result = self.collection.delete_one(
            {
                "_id": ObjectId(journal_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return result.deleted_count > 0
