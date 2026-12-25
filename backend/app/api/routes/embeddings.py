"""API routes for HuggingFace Sentence Transformers and FAISS Semantic Memory Search."""

from fastapi import APIRouter, Depends, status

from app.controllers.embedding_controller import (
    delete_trip_memory_embedding,
    get_trip_embedding_status,
    index_trip_embeddings,
    rebuild_trip_embeddings,
    search_trip_embeddings,
)
from app.schemas.auth import UserResponse
from app.schemas.embedding import (
    EmbeddingStatusResponse,
    IndexTripEmbeddingsResponse,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from app.services.auth.dependencies import get_current_user
from app.services.embeddings.dependencies import get_embedding_service
from app.services.embeddings.embedding_service import EmbeddingService

router = APIRouter(prefix="/api/trips/{trip_id}/embeddings", tags=["Semantic Search & Embeddings"])


@router.get(
    "/status",
    response_model=EmbeddingStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Get FAISS/MongoDB embedding synchronization status for a trip",
)
def read_embedding_status(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> EmbeddingStatusResponse:
    """Return indexed memory count and FAISS synchronization state for an owned trip."""
    return get_trip_embedding_status(trip_id, current_user.id, embedding_service)


@router.post(
    "/index",
    response_model=IndexTripEmbeddingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Index a trip's memories into HuggingFace + FAISS",
)
def index_memories(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> IndexTripEmbeddingsResponse:
    """Encode meaningful trip memory text and upsert into MongoDB and FAISS."""
    return index_trip_embeddings(trip_id, current_user.id, embedding_service)


@router.post(
    "/rebuild",
    response_model=IndexTripEmbeddingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Rebuild and synchronize the FAISS vector index with MongoDB",
)
def rebuild_memories_index(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> IndexTripEmbeddingsResponse:
    """Re-synchronize MongoDB embedding metadata and rebuild the persistent FAISS index."""
    return rebuild_trip_embeddings(trip_id, current_user.id, embedding_service)


@router.post(
    "/search",
    response_model=SemanticSearchResponse,
    status_code=status.HTTP_200_OK,
    summary="Semantic natural-language search over a trip's memories",
)
def search_memories(
    trip_id: str,
    payload: SemanticSearchRequest,
    current_user: UserResponse = Depends(get_current_user),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> SemanticSearchResponse:
    """Return top-k semantically relevant memories strictly filtered to user and trip."""
    return search_trip_embeddings(trip_id, current_user.id, payload, embedding_service)


@router.delete(
    "/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a memory's embedding from MongoDB and FAISS",
)
def remove_memory_embedding(
    trip_id: str,
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> None:
    """Remove a memory's vector from FAISS and metadata from MongoDB."""
    delete_trip_memory_embedding(trip_id, memory_id, current_user.id, embedding_service)
