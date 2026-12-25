"""MongoDB document schema for server-side refresh token sessions."""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

REFRESH_SESSIONS_COLLECTION = "refresh_sessions"


class RefreshSessionDocument(BaseModel):
    """Represents a hashed refresh token session stored in MongoDB."""

    id: str | None = None
    token_id: str
    token_hash: str
    user_id: str
    family_id: str
    expires_at: datetime
    revoked: bool = False
    revoked_at: datetime | None = None
    replaced_by_token_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_used_at: datetime | None = None

    def to_mongo_dict(self) -> dict[str, Any]:
        """Serialize for MongoDB insertion (never contains plaintext tokens)."""
        return {
            "token_id": self.token_id,
            "token_hash": self.token_hash,
            "user_id": self.user_id,
            "family_id": self.family_id,
            "expires_at": self.expires_at,
            "revoked": self.revoked,
            "revoked_at": self.revoked_at,
            "replaced_by_token_id": self.replaced_by_token_id,
            "created_at": self.created_at,
            "last_used_at": self.last_used_at,
        }

    @classmethod
    def from_mongo_doc(cls, doc: dict[str, Any]) -> "RefreshSessionDocument":
        """Construct a RefreshSessionDocument from a raw MongoDB document."""
        return cls(
            id=str(doc["_id"]) if doc.get("_id") is not None else None,
            token_id=doc["token_id"],
            token_hash=doc["token_hash"],
            user_id=doc["user_id"],
            family_id=doc["family_id"],
            expires_at=doc["expires_at"],
            revoked=bool(doc.get("revoked", False)),
            revoked_at=doc.get("revoked_at"),
            replaced_by_token_id=doc.get("replaced_by_token_id"),
            created_at=doc["created_at"],
            last_used_at=doc.get("last_used_at"),
        )
