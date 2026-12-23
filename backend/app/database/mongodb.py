"""MongoDB connection manager (credentials optional during initial startup)."""

import logging
from typing import Any

from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class MongoDBManager:
    """Manages an optional MongoDB client lifecycle."""

    def __init__(self) -> None:
        self.client: MongoClient[dict[str, Any]] | None = None
        self.database: Database[dict[str, Any]] | None = None
        self.db_name: str | None = None

    def connect(self, settings: Settings | None = None) -> None:
        """Initialize the MongoDB client when MONGODB_URI is configured."""
        cfg = settings or get_settings()
        if not cfg.mongodb_uri or not cfg.mongodb_uri.strip():
            logger.info("MongoDB URI not configured; skipping database initialization.")
            return

        try:
            self.client = MongoClient(
                cfg.mongodb_uri,
                serverSelectionTimeoutMS=cfg.mongodb_timeout_ms,
            )
            self.database = self.client[cfg.mongodb_db_name]
            self.db_name = cfg.mongodb_db_name
            logger.info("MongoDB client initialized for database '%s'.", cfg.mongodb_db_name)
        except PyMongoError:
            logger.exception("Failed to initialize MongoDB client.")
            self.client = None
            self.database = None
            self.db_name = None

    def close(self) -> None:
        """Close the MongoDB client if it has been initialized."""
        if self.client is not None:
            self.client.close()
            logger.info("MongoDB client closed.")
        self.client = None
        self.database = None
        self.db_name = None

    def ping(self) -> bool:
        """Return True if MongoDB responds to a ping command."""
        if self.client is None:
            return False
        try:
            self.client.admin.command("ping")
            return True
        except PyMongoError:
            return False

    def get_status(self) -> str:
        """Return the current MongoDB configuration/client status."""
        if self.client is None:
            return "not_configured"
        return "configured"

    def get_database(self) -> Database[dict[str, Any]] | None:
        """Return the active MongoDB database handle, or None if unavailable."""
        return self.database


mongodb_manager = MongoDBManager()


def get_database() -> Database[dict[str, Any]] | None:
    """FastAPI dependency returning the configured MongoDB database handle."""
    return mongodb_manager.get_database()
