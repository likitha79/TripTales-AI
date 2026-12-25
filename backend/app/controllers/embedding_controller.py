"""Controller functions for HuggingFace Embeddings and FAISS Semantic Search."""

from app.schemas.embedding import (
    EmbeddingStatusResponse,
    IndexTripEmbeddingsResponse,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from app.services.embeddings.embedding_service import EmbeddingService


def get_trip_embedding_status(
    trip_id: str,
    user_id: str,
    embedding_service: EmbeddingService,
) -> EmbeddingStatusResponse:
    """Coordinate checking FAISS/MongoDB embedding synchronization status."""
    return embedding_service.get_status(trip_id, user_id)


def index_trip_embeddings(
    trip_id: str,
    user_id: str,
    embedding_service: EmbeddingService,
) -> IndexTripEmbeddingsResponse:
    """Coordinate indexing a trip's memories into MongoDB and FAISS."""
    return embedding_service.index_trip(trip_id, user_id)


def rebuild_trip_embeddings(
    trip_id: str,
    user_id: str,
    embedding_service: EmbeddingService,
) -> IndexTripEmbeddingsResponse:
    """Coordinate rebuilding and synchronizing the FAISS index with MongoDB."""
    return embedding_service.rebuild_index(trip_id, user_id)


def search_trip_embeddings(
    trip_id: str,
    user_id: str,
    payload: SemanticSearchRequest,
    embedding_service: EmbeddingService,
) -> SemanticSearchResponse:
    """Coordinate semantic similarity search over an owned trip's memories."""
    return embedding_service.search_trip(
        trip_id=trip_id,
        user_id=user_id,
        query=payload.query,
        top_k=payload.top_k,
    )


def delete_trip_memory_embedding(
    trip_id: str,
    memory_id: str,
    user_id: str,
    embedding_service: EmbeddingService,
) -> None:
    """Coordinate deleting a memory's embedding from MongoDB and FAISS."""
    embedding_service.delete_memory_embedding(trip_id, memory_id, user_id)
