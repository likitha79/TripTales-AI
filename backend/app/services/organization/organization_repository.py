"""MongoDB repository helpers for the `trip_organizations` collection."""

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, ReturnDocument
from pymongo.database import Database

from app.models.organization import (
    TRIP_ORGANIZATIONS_COLLECTION,
    TripOrganizationDocument,
)

logger = logging.getLogger(__name__)

TRIP_ORGANIZATIONS_TRIP_UNIQUE_INDEX_NAME = "idx_trip_organizations_trip_unique"
TRIP_ORGANIZATIONS_USER_TRIP_INDEX_NAME = "idx_trip_organizations_user_trip"


def ensure_organization_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes supporting idempotent per-trip organization and ownership lookup."""
    collection = database[TRIP_ORGANIZATIONS_COLLECTION]
    idx_trip = collection.create_index(
        [("trip_id", ASCENDING)],
        unique=True,
        name=TRIP_ORGANIZATIONS_TRIP_UNIQUE_INDEX_NAME,
    )
    idx_user_trip = collection.create_index(
        [("user_id", ASCENDING), ("trip_id", ASCENDING)],
        name=TRIP_ORGANIZATIONS_USER_TRIP_INDEX_NAME,
    )
    logger.info(
        "Ensured indexes '%s', '%s' on '%s'.",
        idx_trip,
        idx_user_trip,
        TRIP_ORGANIZATIONS_COLLECTION,
    )
    return [idx_trip, idx_user_trip]


class OrganizationRepository:
    """Data access layer for trip organization documents."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[TRIP_ORGANIZATIONS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on `trip_organizations`."""
        ensure_organization_indexes(self.database)

    def find_by_trip_id(
        self,
        trip_id: str,
        user_id: str,
    ) -> TripOrganizationDocument | None:
        """Retrieve an organization document for a specific trip and user."""
        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return None
        doc = self.collection.find_one(
            {
                "trip_id": ObjectId(trip_id),
                "user_id": ObjectId(user_id),
            }
        )
        if doc is None:
            return None
        return TripOrganizationDocument.from_mongo_doc(doc)

    def upsert_for_trip(
        self,
        organization: TripOrganizationDocument,
    ) -> TripOrganizationDocument:
        """Idempotently insert or update the organization document for a trip."""
        payload = organization.to_mongo_dict()
        generated_at = payload.pop("generated_at")
        doc = self.collection.find_one_and_update(
            {
                "trip_id": ObjectId(organization.trip_id),
                "user_id": ObjectId(organization.user_id),
            },
            {
                "$set": payload,
                "$setOnInsert": {"generated_at": generated_at},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return TripOrganizationDocument.from_mongo_doc(doc)
