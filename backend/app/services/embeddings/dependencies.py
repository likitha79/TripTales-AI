"""Reusable FastAPI dependencies for HuggingFace Embeddings and FAISS Vector Search."""

from functools import lru_cache
from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.embeddings.embedder import SentenceTransformerEmbedder, TextEmbedder
from app.services.embeddings.embedding_service import EmbeddingService
from app.services.embeddings.faiss_store import FaissVectorStore, get_faiss_vector_store
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService


@lru_cache
def _cached_embedder(model_name: str) -> SentenceTransformerEmbedder:
    settings = get_settings()
    return SentenceTransformerEmbedder(settings=settings)


def get_text_embedder(
    settings: Settings = Depends(get_settings),
) -> TextEmbedder:
    """Provide a cached SentenceTransformerEmbedder."""
    return _cached_embedder(settings.embedding_model_name)


def get_embedding_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
    embedder: TextEmbedder = Depends(get_text_embedder),
    vector_store: FaissVectorStore = Depends(get_faiss_vector_store),
) -> EmbeddingService:
    """Provide an EmbeddingService bound to MongoDB, TripService, Embedder, and FAISS."""
    return EmbeddingService(
        database=database,
        trip_service=trip_service,
        settings=settings,
        embedder=embedder,
        vector_store=vector_store,
    )
