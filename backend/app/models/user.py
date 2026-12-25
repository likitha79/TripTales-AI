"""User document model for MongoDB persistence."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

USERS_COLLECTION = "users"


def normalize_email(email: str) -> str:
    """Normalize email addresses for case-insensitive uniqueness and lookup."""
    return email.strip().lower()


def _ensure_utc(value: datetime) -> datetime:
    """Ensure datetimes read from MongoDB are timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(slots=True)
class UserDocument:
    """Domain representation of a user stored in the MongoDB `users` collection."""

    full_name: str
    email: str
    hashed_password: str
    created_at: datetime
    updated_at: datetime
    id: str | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize user fields for insertion into MongoDB."""
        return {
            "full_name": self.full_name,
            "email": normalize_email(self.email),
            "hashed_password": self.hashed_password,
            "created_at": _ensure_utc(self.created_at),
            "updated_at": _ensure_utc(self.updated_at),
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, Any]) -> "UserDocument":
        """Construct a UserDocument from a raw MongoDB document."""
        return cls(
            id=str(doc["_id"]),
            full_name=doc["full_name"],
            email=normalize_email(doc["email"]),
            hashed_password=doc["hashed_password"],
            created_at=_ensure_utc(doc["created_at"]),
            updated_at=_ensure_utc(doc["updated_at"]),
        )
