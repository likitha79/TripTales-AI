"""MongoDB repository helpers for the `travel_stories` collection."""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from app.models.story import (
    TRAVEL_STORIES_COLLECTION,
    StoryStatus,
    TravelStoryDocument,
)

logger = logging.getLogger(__name__)

TRAVEL_STORIES_TRIP_USER_CREATED_INDEX_NAME = "idx_travel_stories_trip_user_created"
TRAVEL_STORIES_GROUP_VERSION_INDEX_NAME = "idx_travel_stories_group_version"
TRAVEL_STORIES_TRIP_USER_SELECTED_INDEX_NAME = "idx_travel_stories_trip_user_selected"


def ensure_story_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes supporting trip ownership, version history, and final selection."""
    collection = database[TRAVEL_STORIES_COLLECTION]
    idx_trip_user = collection.create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING), ("created_at", DESCENDING)],
        name=TRAVEL_STORIES_TRIP_USER_CREATED_INDEX_NAME,
    )
    idx_group_version = collection.create_index(
        [("trip_id", ASCENDING), ("story_group_id", ASCENDING), ("version", DESCENDING)],
        name=TRAVEL_STORIES_GROUP_VERSION_INDEX_NAME,
    )
    idx_selected = collection.create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING), ("is_selected", ASCENDING)],
        name=TRAVEL_STORIES_TRIP_USER_SELECTED_INDEX_NAME,
    )
    logger.info(
        "Ensured indexes '%s', '%s', '%s' on '%s'.",
        idx_trip_user,
        idx_group_version,
        idx_selected,
        TRAVEL_STORIES_COLLECTION,
    )
    return [idx_trip_user, idx_group_version, idx_selected]


class StoryRepository:
    """Data access layer for versioned travel story documents."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[TRAVEL_STORIES_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on `travel_stories`."""
        ensure_story_indexes(self.database)

    def insert_story(self, story: TravelStoryDocument) -> TravelStoryDocument:
        """Insert a new story version document."""
        payload = story.to_mongo_dict()
        result = self.collection.insert_one(payload)
        stored = dict(payload)
        stored["_id"] = result.inserted_id
        return TravelStoryDocument.from_mongo_doc(stored)

    def find_by_id(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
    ) -> TravelStoryDocument | None:
        """Find a single story version owned by the user for a trip."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(story_id)
            and ObjectId.is_valid(user_id)
        ):
            return None
        doc = self.collection.find_one(
            {
                "_id": ObjectId(story_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        if doc is None:
            return None
        return TravelStoryDocument.from_mongo_doc(doc)

    def list_by_trip(
        self,
        trip_id: str,
        user_id: str,
        story_group_id: str | None = None,
        selected_only: bool = False,
    ) -> list[TravelStoryDocument]:
        """List story versions for an owned trip, newest/highest version first."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        query: dict[str, Any] = {
            "trip_id": ObjectId(trip_id),
            "user_id": ObjectId(user_id),
        }
        if story_group_id:
            query["story_group_id"] = story_group_id
        if selected_only:
            query["is_selected"] = True
        cursor = self.collection.find(query).sort(
            [("created_at", DESCENDING), ("version", DESCENDING)]
        )
        return [TravelStoryDocument.from_mongo_doc(doc) for doc in cursor]

    def get_next_version(
        self,
        trip_id: str,
        user_id: str,
        story_group_id: str,
    ) -> int:
        """Compute the next sequential version number within a story group."""
        existing = self.list_by_trip(
            trip_id=trip_id,
            user_id=user_id,
            story_group_id=story_group_id,
        )
        if not existing:
            return 1
        return max(item.version for item in existing) + 1

    def select_version(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
        story_group_id: str,
    ) -> TravelStoryDocument | None:
        """Mark one story version as selected/final and unselect others in the same group."""
        target = self.find_by_id(trip_id, story_id, user_id)
        if target is None:
            return None

        now = datetime.now(timezone.utc)
        siblings = self.list_by_trip(
            trip_id=trip_id,
            user_id=user_id,
            story_group_id=story_group_id,
        )
        for sibling in siblings:
            if sibling.id is None or sibling.id == story_id:
                continue
            if sibling.is_selected:
                self.collection.update_one(
                    {"_id": ObjectId(sibling.id)},
                    {
                        "$set": {
                            "is_selected": False,
                            "updated_at": now,
                        }
                    },
                )

        self.collection.update_one(
            {"_id": ObjectId(story_id)},
            {
                "$set": {
                    "is_selected": True,
                    "status": StoryStatus.FINAL.value,
                    "updated_at": now,
                }
            },
        )
        return self.find_by_id(trip_id, story_id, user_id)

    def delete_by_id(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
    ) -> bool:
        """Delete a single story version for an owned trip."""
        if not (
            ObjectId.is_valid(trip_id)
            and ObjectId.is_valid(story_id)
            and ObjectId.is_valid(user_id)
        ):
            return False
        result = self.collection.delete_one(
            {
                "_id": ObjectId(story_id),
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        return result.deleted_count > 0
