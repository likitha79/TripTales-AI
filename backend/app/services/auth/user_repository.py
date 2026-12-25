"""MongoDB repository helpers for the `users` collection."""

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING
from pymongo.database import Database

from app.models.user import USERS_COLLECTION, UserDocument, normalize_email

logger = logging.getLogger(__name__)

EMAIL_UNIQUE_INDEX_NAME = "idx_users_email_unique"


def ensure_user_indexes(database: Database[dict[str, Any]]) -> str:
    """Create the unique index on normalized email for the `users` collection."""
    collection = database[USERS_COLLECTION]
    index_name = collection.create_index(
        [("email", ASCENDING)],
        unique=True,
        name=EMAIL_UNIQUE_INDEX_NAME,
    )
    logger.info("Ensured unique email index '%s' on '%s'.", index_name, USERS_COLLECTION)
    return index_name


class UserRepository:
    """Data access layer for user documents using the shared MongoDB database."""

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self.database = database
        self.collection = database[USERS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Ensure required indexes exist on the `users` collection."""
        ensure_user_indexes(self.database)

    def find_by_email(self, email: str) -> UserDocument | None:
        """Find a user by normalized email address."""
        doc = self.collection.find_one({"email": normalize_email(email)})
        if doc is None:
            return None
        return UserDocument.from_mongo_doc(doc)

    def find_by_id(self, user_id: str) -> UserDocument | None:
        """Find a user by stringified MongoDB ObjectId."""
        if not ObjectId.is_valid(user_id):
            return None
        doc = self.collection.find_one({"_id": ObjectId(user_id)})
        if doc is None:
            return None
        return UserDocument.from_mongo_doc(doc)

    def create(self, user: UserDocument) -> UserDocument:
        """Insert a new user document and return it with the assigned ID."""
        document = user.to_mongo_dict()
        result = self.collection.insert_one(document)
        return UserDocument(
            id=str(result.inserted_id),
            full_name=document["full_name"],
            email=document["email"],
            hashed_password=document["hashed_password"],
            created_at=document["created_at"],
            updated_at=document["updated_at"],
        )
