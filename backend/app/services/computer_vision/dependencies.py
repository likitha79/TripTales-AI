"""Reusable FastAPI dependencies for AI-based image understanding."""

import os
from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.computer_vision.vision_service import ComputerVisionService
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService


def _get_optional_embedding_service(
    database: Database[dict[str, Any]] | None,
    trip_service: TripService,
    settings: Settings,
) -> Any | None:
    if not settings.auto_index_on_upload:
        return None
    if settings.app_env.strip().lower() == "test" or os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    from app.services.embeddings.dependencies import get_text_embedder
    from app.services.embeddings.embedding_service import EmbeddingService
    from app.services.embeddings.faiss_store import get_faiss_vector_store

    return EmbeddingService(
        database=database,
        trip_service=trip_service,
        settings=settings,
        embedder=get_text_embedder(settings),
        vector_store=get_faiss_vector_store(settings),
    )


def get_computer_vision_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
) -> ComputerVisionService:
    """Provide a ComputerVisionService bound to MongoDB, TripService, Settings, and Embeddings."""
    return ComputerVisionService(
        database=database,
        trip_service=trip_service,
        settings=settings,
        embedding_service=_get_optional_embedding_service(database, trip_service, settings),
    )
