"""MongoDB repository helpers for the `refresh_sessions` collection."""

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING
from pymongo.database import Database

from app.models.refresh_session import REFRESH_SESSIONS_COLLECTION, RefreshSessionDocument

logger = logging.getLogger(__name__)

TOKEN_ID_UNIQUE_INDEX_NAME = "idx_refresh_sessions_token_id_unique"
USER_ID_INDEX_NAME = "idx_refresh_sessions_user_id"
FAMILY_ID_INDEX_NAME = "idx_refresh_sessions_family_id"
EXPIRES_AT_TTL_INDEX_NAME = "idx_refresh_sessions_expires_at_ttl"


def ensure_refresh_session_indexes(database: Database[dict[str, Any]]) -> list[str]:
    """Create indexes for unique token IDs, user/family lookups, and TTL expiry."""
    collection = database[REFRESH_SESSIONS_COLLECTION]
    created = [
        collection.create_index(
            [("token_id", ASCENDING)],
            unique=True,
            name=TOKEN_ID_UNIQUE_INDEX_NAME,
        ),
        collection.create_index(
            [("user_id", ASCENDING)],
            name=USER_ID_INDEX_NAME,
        ),
        collection.create_index(
            [("family_id", ASCENDING)],
            name=FAMILY_ID_INDEX_NAME,
        ),
        collection.create_index(
            [("expires_at", ASCENDING)],
            expireAfterSeconds=0,
            name=EXPIRES_AT_TTL_INDEX_NAME,
        ),
    ]
    logger.info("Ensured refresh session indexes on '%s'.", REFRESH_SESSIONS_COLLECTION)
    return created


class RefreshSessionRepository:
    """Data access layer for server-side refresh token sessions."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[REFRESH_SESSIONS_COLLECTION]

    def create(self, session: RefreshSessionDocument) -> RefreshSessionDocument:
        """Insert a hashed refresh session document."""
        doc = session.to_mongo_dict()
        result = self.collection.insert_one(doc)
        return session.model_copy(update={"id": str(result.inserted_id)})

    def find_by_token_id(self, token_id: str) -> RefreshSessionDocument | None:
        """Look up a refresh session by its JWT jti identifier."""
        doc = self.collection.find_one({"token_id": token_id})
        if doc is None:
            return None
        return RefreshSessionDocument.from_mongo_doc(doc)

    def revoke_and_replace(
        self,
        token_id: str,
        replaced_by_token_id: str,
        now: datetime | None = None,
    ) -> bool:
        """Mark an active refresh session as rotated and link to its replacement."""
        ts = now or datetime.now(timezone.utc)
        result = self.collection.update_one(
            {"token_id": token_id, "revoked": False},
            {
                "$set": {
                    "revoked": True,
                    "revoked_at": ts,
                    "last_used_at": ts,
                    "replaced_by_token_id": replaced_by_token_id,
                }
            },
        )
        return bool(result.modified_count)

    def revoke_by_token_id(self, token_id: str, now: datetime | None = None) -> bool:
        """Revoke a single refresh session by token_id."""
        ts = now or datetime.now(timezone.utc)
        result = self.collection.update_one(
            {"token_id": token_id, "revoked": False},
            {"$set": {"revoked": True, "revoked_at": ts}},
        )
        return bool(result.modified_count)

    def revoke_family(self, family_id: str, now: datetime | None = None) -> int:
        """Revoke every refresh session belonging to a rotation family."""
        ts = now or datetime.now(timezone.utc)
        result = self.collection.update_many(
            {"family_id": family_id, "revoked": False},
            {"$set": {"revoked": True, "revoked_at": ts}},
        )
        return int(result.modified_count)
