"""MongoDB repository helpers for People Albums (`trip_person_groups` and `trip_face_records`)."""

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.database import Database

from app.models.people import (
    TRIP_FACE_RECORDS_COLLECTION,
    TRIP_PERSON_GROUPS_COLLECTION,
    FaceRecordDocument,
    FaceStatus,
    PersonGroupDocument,
)
from app.models.trip import TRIPS_COLLECTION

logger = logging.getLogger(__name__)

PEOPLE_GROUPS_TRIP_USER_INDEX = "idx_people_groups_trip_user"
PEOPLE_FACES_TRIP_MEM_INDEX = "idx_people_faces_trip_memory"
PEOPLE_FACES_TRIP_GROUP_INDEX = "idx_people_faces_trip_group"


def ensure_people_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Ensure indexes exist for People Albums collections."""
    idx_groups = database[TRIP_PERSON_GROUPS_COLLECTION].create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING), ("photo_count", DESCENDING)],
        name=PEOPLE_GROUPS_TRIP_USER_INDEX,
    )
    idx_faces_mem = database[TRIP_FACE_RECORDS_COLLECTION].create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING), ("memory_id", ASCENDING)],
        name=PEOPLE_FACES_TRIP_MEM_INDEX,
    )
    idx_faces_grp = database[TRIP_FACE_RECORDS_COLLECTION].create_index(
        [("trip_id", ASCENDING), ("user_id", ASCENDING), ("group_id", ASCENDING)],
        name=PEOPLE_FACES_TRIP_GROUP_INDEX,
    )
    logger.info("Ensured People Albums indexes: %s, %s, %s.", idx_groups, idx_faces_mem, idx_faces_grp)
    return [idx_groups, idx_faces_mem, idx_faces_grp]


class PeopleRepository:
    """Data access layer for trip-scoped Person groups and Face records."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.groups_col = database[TRIP_PERSON_GROUPS_COLLECTION]
        self.faces_col = database[TRIP_FACE_RECORDS_COLLECTION]
        self.trips_col = database[TRIPS_COLLECTION]

    def is_grouping_enabled(self, trip_id: str, user_id: str) -> bool:
        """Return whether People grouping is enabled for this trip (defaults to True)."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return True
        doc = self.trips_col.find_one({"_id": ObjectId(trip_id), "user_id": ObjectId(user_id)})
        if doc is None:
            return True
        return bool(doc.get("people_grouping_enabled", True))

    def set_grouping_enabled(self, trip_id: str, user_id: str, enabled: bool) -> None:
        """Persist per-trip People grouping privacy preference."""
        self.trips_col.update_one(
            {"_id": ObjectId(trip_id), "user_id": ObjectId(user_id)},
            {"$set": {"people_grouping_enabled": enabled, "updated_at": datetime.now(timezone.utc)}},
        )

    def insert_group(self, group: PersonGroupDocument) -> PersonGroupDocument:
        doc = group.to_mongo_dict()
        res = self.groups_col.insert_one(doc)
        stored = dict(doc)
        stored["_id"] = res.inserted_id
        return PersonGroupDocument.from_mongo_doc(stored)

    def find_group(self, trip_id: str, group_id: str, user_id: str) -> PersonGroupDocument | None:
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(group_id) or not ObjectId.is_valid(user_id):
            return None
        doc = self.groups_col.find_one(
            {"_id": ObjectId(group_id), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        )
        return PersonGroupDocument.from_mongo_doc(doc) if doc else None

    def list_groups(self, trip_id: str, user_id: str) -> list[PersonGroupDocument]:
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        cursor = self.groups_col.find(
            {"trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        ).sort([("photo_count", DESCENDING), ("created_at", ASCENDING)])
        return [PersonGroupDocument.from_mongo_doc(d) for d in cursor]

    def update_group(
        self,
        trip_id: str,
        group_id: str,
        user_id: str,
        updates: dict[str, Any],
    ) -> PersonGroupDocument | None:
        payload = dict(updates)
        payload["updated_at"] = datetime.now(timezone.utc)
        filt = {"_id": ObjectId(group_id), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        res = self.groups_col.update_one(filt, {"$set": payload})
        if res.matched_count == 0:
            return None
        doc = self.groups_col.find_one(filt)
        return PersonGroupDocument.from_mongo_doc(doc) if doc else None

    def delete_group(self, trip_id: str, group_id: str, user_id: str) -> bool:
        res = self.groups_col.delete_one(
            {"_id": ObjectId(group_id), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        )
        return res.deleted_count > 0

    def insert_face(self, face: FaceRecordDocument) -> FaceRecordDocument:
        doc = face.to_mongo_dict()
        res = self.faces_col.insert_one(doc)
        stored = dict(doc)
        stored["_id"] = res.inserted_id
        return FaceRecordDocument.from_mongo_doc(stored)

    def find_face(self, trip_id: str, face_id: str, user_id: str) -> FaceRecordDocument | None:
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(face_id) or not ObjectId.is_valid(user_id):
            return None
        doc = self.faces_col.find_one(
            {"_id": ObjectId(face_id), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        )
        return FaceRecordDocument.from_mongo_doc(doc) if doc else None

    def list_faces(
        self,
        trip_id: str,
        user_id: str,
        group_id: str | None = None,
        status: FaceStatus | None = None,
        memory_id: str | None = None,
    ) -> list[FaceRecordDocument]:
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return []
        query: dict[str, Any] = {"trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        if group_id is not None:
            query["group_id"] = ObjectId(group_id)
        if status is not None:
            query["status"] = status.value
        if memory_id is not None:
            query["memory_id"] = ObjectId(memory_id)
        cursor = self.faces_col.find(query).sort([("created_at", ASCENDING)])
        return [FaceRecordDocument.from_mongo_doc(d) for d in cursor]

    def update_face(
        self,
        trip_id: str,
        face_id: str,
        user_id: str,
        updates: dict[str, Any],
    ) -> FaceRecordDocument | None:
        payload = dict(updates)
        payload["updated_at"] = datetime.now(timezone.utc)
        filt = {"_id": ObjectId(face_id), "trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        res = self.faces_col.update_one(filt, {"$set": payload})
        if res.matched_count == 0:
            return None
        doc = self.faces_col.find_one(filt)
        return FaceRecordDocument.from_mongo_doc(doc) if doc else None

    def delete_faces_for_memory(self, trip_id: str, memory_id: str, user_id: str) -> list[FaceRecordDocument]:
        existing = self.list_faces(trip_id, user_id, memory_id=memory_id)
        if existing:
            self.faces_col.delete_many(
                {
                    "trip_id": ObjectId(trip_id),
                    "user_id": ObjectId(user_id),
                    "memory_id": ObjectId(memory_id),
                }
            )
        return existing

    def delete_all_trip_people_data(self, trip_id: str, user_id: str) -> list[FaceRecordDocument]:
        faces = self.list_faces(trip_id, user_id)
        self.faces_col.delete_many({"trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)})
        self.groups_col.delete_many({"trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)})
        return faces
