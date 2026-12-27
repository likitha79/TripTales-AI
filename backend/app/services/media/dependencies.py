"""Reusable FastAPI dependencies for multimodal media and memory handling."""

import logging
import os
from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.embeddings.faiss_store import FaissVectorStore, get_faiss_vector_store
from app.services.media.media_service import MediaService
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService

logger = logging.getLogger(__name__)


def _get_optional_embedding_service(
    database: Database[dict[str, Any]] | None,
    trip_service: TripService,
    settings: Settings,
    vector_store: FaissVectorStore,
) -> Any | None:
    if not settings.auto_index_on_upload:
        logger.info("Skipping automatic embedding service initialization (AUTO_INDEX_ON_UPLOAD=false).")
        return None
    if settings.app_env.strip().lower() == "test" or os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    from app.services.embeddings.dependencies import get_text_embedder
    from app.services.embeddings.embedding_service import EmbeddingService

    return EmbeddingService(
        database=database,
        trip_service=trip_service,
        settings=settings,
        embedder=get_text_embedder(settings),
        vector_store=vector_store,
    )


def get_media_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
    vector_store: FaissVectorStore = Depends(get_faiss_vector_store),
) -> MediaService:
    """Provide a MediaService bound to shared MongoDB, TripService, Settings, FAISS, and Embeddings."""
    return MediaService(
        database=database,
        trip_service=trip_service,
        settings=settings,
        vector_store=vector_store,
        embedding_service=_get_optional_embedding_service(
            database, trip_service, settings, vector_store
        ),
    )
