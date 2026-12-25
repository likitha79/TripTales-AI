"""MongoDB repository helpers for the `trip_highlights` collection."""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.database import Database

from app.models.highlight import (
    TRIP_HIGHLIGHTS_COLLECTION,
    HighlightDocument,
    RecommendationStatus,
    UserSelectionStatus,
)

logger = logging.getLogger(__name__)

TRIP_HIGHLIGHTS_TRIP_MEMORY_UNIQUE_INDEX_NAME = "idx_trip_highlights_trip_memory_unique"
TRIP_HIGHLIGHTS_TRIP_DAY_SCORE_INDEX_NAME = "idx_trip_highlights_trip_day_score"


def ensure_highlight_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes supporting idempotent highlight storage and day-wise ranking."""
    collection = database[TRIP_HIGHLIGHTS_COLLECTION]
    idx_unique = collection.create_index(
        [("trip_id", ASCENDING), ("memory_id", ASCENDING)],
        unique=True,
        name=TRIP_HIGHLIGHTS_TRIP_MEMORY_UNIQUE_INDEX_NAME,
    )
    idx_day = collection.create_index(
        [("trip_id", ASCENDING), ("day_number", ASCENDING), ("final_score", DESCENDING)],
        name=TRIP_HIGHLIGHTS_TRIP_DAY_SCORE_INDEX_NAME,
    )
    logger.info(
        "Ensured indexes '%s', '%s' on '%s'.",
        idx_unique,
        idx_day,
        TRIP_HIGHLIGHTS_COLLECTION,
    )
    return [idx_unique, idx_day]


class HighlightRepository:
    """Data access layer for trip highlight documents."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[TRIP_HIGHLIGHTS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on `trip_highlights`."""
        ensure_highlight_indexes(self.database)

    def upsert_highlight(self, highlight: HighlightDocument) -> HighlightDocument:
        """Idempotently insert or update a highlight record by `(trip_id, memory_id)`."""
        payload = highlight.to_mongo_dict()
        generated_at = payload.pop("generated_at")
        doc = self.collection.find_one_and_update(
            {
                "trip_id": ObjectId(highlight.trip_id),
                "memory_id": ObjectId(highlight.memory_id),
                "user_id": ObjectId(highlight.user_id),
            },
            {
                "$set": payload,
                "$setOnInsert": {"generated_at": generated_at},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return HighlightDocument.from_mongo_doc(doc)

    def find_by_trip_and_memory(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> HighlightDocument | None:
        """Find a single highlight record for a trip, memory, and user."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(memory_id)
            and ObjectId.is_valid(user_id)
        ):
            return None
        doc = self.collection.find_one(
            {
                "trip_id": ObjectId(trip_id),
                "memory_id": ObjectId(memory_id),
                "user_id": ObjectId(user_id),
            }
        )
        if doc is None:
            return None
        return HighlightDocument.from_mongo_doc(doc)

    def list_by_trip(
        self,
        trip_id: str,
        user_id: str,
        day_number: int | None = None,
    ) -> list[HighlightDocument]:
        """List highlight records for a trip, optionally filtered by day_number."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        query: dict[str, Any] = {
            "trip_id": ObjectId(trip_id),
            "user_id": ObjectId(user_id),
        }
        if day_number is not None:
            query["day_number"] = day_number
        cursor = self.collection.find(query).sort(
            [("day_number", ASCENDING), ("final_score", DESCENDING)]
        )
        return [HighlightDocument.from_mongo_doc(doc) for doc in cursor]

    def update_selection(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
        user_selection_status: UserSelectionStatus,
        recommendation_status: RecommendationStatus | None = None,
        replaced_by_memory_id: str | None = None,
    ) -> HighlightDocument | None:
        """Update user selection state for an existing highlight record."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(memory_id)
            and ObjectId.is_valid(user_id)
        ):
            return None
        updates: dict[str, Any] = {
            "user_selection_status": user_selection_status.value,
            "replaced_by_memory_id": (
                ObjectId(replaced_by_memory_id) if replaced_by_memory_id else None
            ),
            "updated_at": datetime.now(timezone.utc),
        }
        if recommendation_status is not None:
            updates["recommendation_status"] = recommendation_status.value
        doc = self.collection.find_one_and_update(
            {
                "trip_id": ObjectId(trip_id),
                "memory_id": ObjectId(memory_id),
                "user_id": ObjectId(user_id),
            },
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return HighlightDocument.from_mongo_doc(doc)
