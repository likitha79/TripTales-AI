"""MongoDB repository for saved photo-based social media posts."""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from app.models.social_post import SOCIAL_POSTS_COLLECTION, SocialPostDocument

logger = logging.getLogger(__name__)


def ensure_social_post_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes for trip-scoped and user-scoped social post lookups."""
    collection = database[SOCIAL_POSTS_COLLECTION]
    idx_user_trip = collection.create_index(
        [("user_id", ASCENDING), ("trip_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_social_posts_user_trip_created",
    )
    idx_memory = collection.create_index(
        [("memory_id", ASCENDING)],
        name="idx_social_posts_memory",
    )
    logger.info("Ensured indexes on '%s'.", SOCIAL_POSTS_COLLECTION)
    return [idx_user_trip, idx_memory]


class SocialPostRepository:
    """Data access layer for `social_posts`."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[SOCIAL_POSTS_COLLECTION]

    def create(self, post: SocialPostDocument) -> SocialPostDocument:
        doc = post.to_mongo_dict()
        result = self.collection.insert_one(doc)
        return SocialPostDocument.from_mongo_doc({**doc, "_id": result.inserted_id})

    def list_by_trip(self, trip_id: str, user_id: str) -> list[SocialPostDocument]:
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        cursor = self.collection.find(
            {"trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        ).sort([("created_at", DESCENDING)])
        return [SocialPostDocument.from_mongo_doc(d) for d in cursor]

    def find_by_id(
        self, trip_id: str, post_id: str, user_id: str
    ) -> SocialPostDocument | None:
        if (
            not ObjectId.is_valid(trip_id)
            or not ObjectId.is_valid(post_id)
            or not ObjectId.is_valid(user_id)
        ):
            return None
        doc = self.collection.find_one(
            {
                "_id": ObjectId(post_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return SocialPostDocument.from_mongo_doc(doc) if doc is not None else None

    def update(
        self,
        trip_id: str,
        post_id: str,
        user_id: str,
        updates: dict[str, Any],
    ) -> SocialPostDocument | None:
        if (
            not ObjectId.is_valid(trip_id)
            or not ObjectId.is_valid(post_id)
            or not ObjectId.is_valid(user_id)
        ):
            return None
        payload = {**updates, "updated_at": datetime.now(timezone.utc)}
        result = self.collection.update_one(
            {
                "_id": ObjectId(post_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            },
            {"$set": payload},
        )
        if result.matched_count == 0:
            return None
        return self.find_by_id(trip_id, post_id, user_id)

    def delete(self, trip_id: str, post_id: str, user_id: str) -> bool:
        if (
            not ObjectId.is_valid(trip_id)
            or not ObjectId.is_valid(post_id)
            or not ObjectId.is_valid(user_id)
        ):
            return False
        result = self.collection.delete_one(
            {
                "_id": ObjectId(post_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return bool(result.deleted_count)
