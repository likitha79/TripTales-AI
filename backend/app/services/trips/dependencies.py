"""Reusable FastAPI dependencies for Travel Management."""

from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.embeddings.faiss_store import FaissVectorStore, get_faiss_vector_store
from app.services.trips.trip_service import TripService


def get_trip_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    settings: Settings = Depends(get_settings),
    vector_store: FaissVectorStore = Depends(get_faiss_vector_store),
) -> TripService:
    """Provide a TripService bound to the shared MongoDB database, Settings, and FAISS store."""
    return TripService(database=database, settings=settings, vector_store=vector_store)
