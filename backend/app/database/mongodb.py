"""MongoDB connection manager (credentials optional during startup)."""

import logging
from typing import Any

from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class MongoDBManager:
    """Reusable PyMongo MongoClient lifecycle manager."""

    def __init__(self) -> None:
        self.client: MongoClient[dict[str, Any]] | None = None
        self.database: Database[dict[str, Any]] | None = None
        self.db_name: str | None = None
        self._configured: bool = False
        self._connected: bool = False

    @property
    def is_configured(self) -> bool:
        """Return True if a MongoDB URI was supplied to connect()."""
        return self._configured

    @property
    def is_connected(self) -> bool:
        """Return True if the last ping check succeeded."""
        return self._connected

    def connect(self, settings: Settings | None = None) -> bool:
        """Initialize the MongoDB client and verify connectivity via ping.

        Returns True when the ping succeeds, or False if unconfigured or unreachable.
        Never raises on missing/unreachable MongoDB so the app can still start.
        """
        if self.client is not None:
            self.close()

        cfg = settings or get_settings()
        if not cfg.mongodb_uri or not cfg.mongodb_uri.strip():
            self._configured = False
            self._connected = False
            logger.info("MongoDB URI not configured; skipping database connection.")
            return False

        self._configured = True
        try:
            self.client = MongoClient(
                cfg.mongodb_uri,
                serverSelectionTimeoutMS=cfg.mongodb_timeout_ms,
                connectTimeoutMS=cfg.mongodb_connect_timeout_ms,
                socketTimeoutMS=cfg.mongodb_socket_timeout_ms,
            )
            self.database = self.client[cfg.mongodb_database]
            self.db_name = cfg.mongodb_database
        except (PyMongoError, ValueError, TypeError) as exc:
            # Log only the exception type so credentials/URI details are never exposed.
            logger.error("Failed to initialize MongoDB client (%s).", type(exc).__name__)
            self.client = None
            self.database = None
            self.db_name = None
            self._connected = False
            return False

        if self.ping():
            logger.info("Connected to MongoDB database '%s'.", cfg.mongodb_database)
            return True

        logger.warning(
            "MongoDB client initialized for database '%s', but ping check failed.",
            cfg.mongodb_database,
        )
        return False

    def close(self) -> None:
        """Close the MongoDB client and reset manager state."""
        if self.client is not None:
            self.client.close()
            logger.info("MongoDB client closed.")
        self.client = None
        self.database = None
        self.db_name = None
        self._configured = False
        self._connected = False

    def ping(self) -> bool:
        """Run a MongoDB ping command and update connection state."""
        if self.client is None:
            self._connected = False
            return False
        try:
            self.client.admin.command("ping")
            self._connected = True
            return True
        except PyMongoError as exc:
            self._connected = False
            logger.warning("MongoDB ping failed (%s).", type(exc).__name__)
            return False

    def get_status(self) -> str:
        """Return the live MongoDB status: not_configured, connected, or disconnected."""
        if not self._configured:
            return "not_configured"
        if self.client is None:
            return "disconnected"
        return "connected" if self.ping() else "disconnected"

    def get_database(self) -> Database[dict[str, Any]] | None:
        """Return the active MongoDB database handle, or None if unavailable."""
        return self.database


mongodb_manager = MongoDBManager()


def get_database() -> Database[dict[str, Any]] | None:
    """FastAPI dependency returning the configured MongoDB database handle."""
    return mongodb_manager.get_database()
