"""MongoDB repository helpers for the `image_analyses` collection."""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, ReturnDocument
from pymongo.database import Database

from app.models.image_analysis import (
    IMAGE_ANALYSES_COLLECTION,
    AnalysisStatus,
    ImageAnalysisDocument,
)

logger = logging.getLogger(__name__)

IMAGE_ANALYSES_MEMORY_UNIQUE_INDEX_NAME = "idx_image_analyses_memory_unique"


def ensure_image_analysis_indexes(database: Database[dict[str, Any]]) -> str:
    """Create a unique index on `memory_id` in `image_analyses`."""
    collection = database[IMAGE_ANALYSES_COLLECTION]
    index_name = collection.create_index(
        [("memory_id", ASCENDING)],
        unique=True,
        name=IMAGE_ANALYSES_MEMORY_UNIQUE_INDEX_NAME,
    )
    logger.info(
        "Ensured unique index '%s' on '%s'.",
        index_name,
        IMAGE_ANALYSES_COLLECTION,
    )
    return index_name


class ImageAnalysisRepository:
    """Data access layer for photo AI analysis documents."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[IMAGE_ANALYSES_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on `image_analyses`."""
        ensure_image_analysis_indexes(self.database)

    def find_by_memory_id(self, memory_id: str) -> ImageAnalysisDocument | None:
        """Retrieve an analysis record by memory ID."""
        if not ObjectId.is_valid(memory_id):
            return None
        doc = self.collection.find_one({"memory_id": ObjectId(memory_id)})
        if doc is None:
            return None
        return ImageAnalysisDocument.from_mongo_doc(doc)

    def list_by_trip(
        self,
        trip_id: str,
        user_id: str,
    ) -> list[ImageAnalysisDocument]:
        """List all image analysis records for a specific trip and user."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        cursor = self.collection.find(
            {
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return [ImageAnalysisDocument.from_mongo_doc(doc) for doc in cursor]

    def create_processing(self, analysis: ImageAnalysisDocument) -> ImageAnalysisDocument:
        """Insert a new analysis record in `processing` state."""
        document = analysis.to_mongo_dict()
        result = self.collection.insert_one(document)
        stored = dict(document)
        stored["_id"] = result.inserted_id
        return ImageAnalysisDocument.from_mongo_doc(stored)

    def mark_retry_processing(
        self,
        memory_id: str,
        model: str,
    ) -> ImageAnalysisDocument | None:
        """Transition a failed analysis record back to `processing` for retry."""
        if not ObjectId.is_valid(memory_id):
            return None
        now = datetime.now(timezone.utc)
        doc = self.collection.find_one_and_update(
            {
                "memory_id": ObjectId(memory_id),
                "status": AnalysisStatus.FAILED.value,
            },
            {
                "$set": {
                    "status": AnalysisStatus.PROCESSING.value,
                    "model": model,
                    "error_message": None,
                    "updated_at": now,
                },
                "$inc": {"attempt_count": 1},
            },
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return ImageAnalysisDocument.from_mongo_doc(doc)

    def mark_completed(
        self,
        memory_id: str,
        model: str,
        result: dict[str, Any],
    ) -> ImageAnalysisDocument | None:
        """Persist a completed structured analysis result."""
        if not ObjectId.is_valid(memory_id):
            return None
        now = datetime.now(timezone.utc)
        doc = self.collection.find_one_and_update(
            {"memory_id": ObjectId(memory_id)},
            {
                "$set": {
                    "status": AnalysisStatus.COMPLETED.value,
                    "model": model,
                    "result": result,
                    "error_message": None,
                    "analyzed_at": now,
                    "updated_at": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return ImageAnalysisDocument.from_mongo_doc(doc)

    def mark_failed(
        self,
        memory_id: str,
        error_message: str,
    ) -> ImageAnalysisDocument | None:
        """Record a failed analysis attempt without touching original memory media."""
        if not ObjectId.is_valid(memory_id):
            return None
        now = datetime.now(timezone.utc)
        doc = self.collection.find_one_and_update(
            {"memory_id": ObjectId(memory_id)},
            {
                "$set": {
                    "status": AnalysisStatus.FAILED.value,
                    "error_message": error_message,
                    "updated_at": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return ImageAnalysisDocument.from_mongo_doc(doc)
