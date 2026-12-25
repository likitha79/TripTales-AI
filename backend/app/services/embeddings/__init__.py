"""Embeddings and FAISS vector search service module."""

from app.services.embeddings.embedder import (
    EmbeddingError,
    SentenceTransformerEmbedder,
    TextEmbedder,
    build_memory_embedding_text,
)
from app.services.embeddings.embedding_repository import (
    EmbeddingRepository,
    ensure_embedding_indexes,
)
from app.services.embeddings.embedding_service import EmbeddingService
from app.services.embeddings.faiss_store import FaissVectorStore

__all__ = [
    "EmbeddingError",
    "EmbeddingRepository",
    "EmbeddingService",
    "FaissVectorStore",
    "SentenceTransformerEmbedder",
    "TextEmbedder",
    "build_memory_embedding_text",
    "ensure_embedding_indexes",
]
