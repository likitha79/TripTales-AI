"""Service layer for HuggingFace Sentence Transformers and FAISS semantic memory search."""

import logging
import time
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.embedding import MemoryEmbeddingDocument
from app.models.memory import MemoryDocument, MemoryType
from app.schemas.embedding import (
    EmbeddingStatusResponse,
    IndexTripEmbeddingsResponse,
    SemanticSearchHit,
    SemanticSearchResponse,
)
from app.services.computer_vision.analysis_repository import ImageAnalysisRepository
from app.services.embeddings.embedder import (
    EmbeddingError,
    TextEmbedder,
    build_memory_embedding_text,
    compute_text_hash,
)
from app.services.embeddings.embedding_repository import EmbeddingRepository
from app.services.embeddings.faiss_store import FaissVectorStore
from app.services.media.memory_repository import MemoryRepository
from app.services.organization.organizer import resolve_effective_timestamp
from app.services.travel_map.location_repository import LocationRepository
from app.services.trips.trip_service import TripService
from app.utils.metrics import record_faiss_indexing, record_semantic_search
from app.utils.observability import trace_operation

logger = logging.getLogger(__name__)


def _safe_thumbnail_url(trip_id: str, memory: MemoryDocument) -> str | None:
    if memory.id is None:
        return None
    if memory.memory_type == MemoryType.PHOTO and memory.storage_path:
        return f"/api/trips/{trip_id}/memories/{memory.id}/media"
    if memory.memory_type == MemoryType.VIDEO:
        frames = memory.metadata.get("frames")
        if isinstance(frames, list) and frames:
            return f"/api/trips/{trip_id}/memories/{memory.id}/media"
    return None


class EmbeddingService:
    """Coordinates memory text extraction, SentenceTransformer encoding, MongoDB, and FAISS."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        trip_service: TripService,
        settings: Settings,
        embedder: TextEmbedder,
        vector_store: FaissVectorStore,
    ) -> None:
        self.database = database
        self.trip_service = trip_service
        self.settings = settings
        self.embedder = embedder
        self.vector_store = vector_store

    def _get_repositories(
        self,
    ) -> tuple[
        MemoryRepository,
        ImageAnalysisRepository,
        LocationRepository,
        EmbeddingRepository,
    ]:
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return (
            MemoryRepository(self.database),
            ImageAnalysisRepository(self.database),
            LocationRepository(self.database),
            EmbeddingRepository(self.database),
        )

    def _sync_vector_id_floor(self, emb_repo: EmbeddingRepository) -> None:
        """Ensure FAISS vector ID allocator stays above all existing MongoDB vector IDs."""
        try:
            all_records = emb_repo.list_all()
            if not isinstance(all_records, (list, tuple)):
                return
            max_vid = max(
                (int(rec.vector_id) for rec in all_records if isinstance(getattr(rec, "vector_id", None), int)),
                default=0,
            )
        except Exception:
            return
        if max_vid > 0:
            self.vector_store.ensure_next_vector_id(max_vid + 1)

    def get_status(self, trip_id: str, user_id: str) -> EmbeddingStatusResponse:
        """Return synchronization status between MongoDB and FAISS for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        mem_repo, analysis_repo, loc_repo, emb_repo = self._get_repositories()
        memories = mem_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}
        eligible_count = sum(
            1
            for m in memories
            if m.id is not None
            and build_memory_embedding_text(m, analyses.get(m.id), locations.get(m.id)) is not None
        )
        mongo_records = emb_repo.list_by_trip(trip_id, user_id)
        faiss_count = self.vector_store.count_for_trip(user_id=user_id, trip_id=trip_id)
        return EmbeddingStatusResponse(
            trip_id=trip_id,
            model_name=self.embedder.model_name,
            indexed_memories=len(mongo_records),
            faiss_total_vectors=faiss_count,
            synchronized=(len(mongo_records) == faiss_count and self.vector_store.is_available),
            total_memories=len(memories),
            missing_embeddings=max(0, eligible_count - len(mongo_records)),
            index_available=self.vector_store.is_available,
            load_error=self.vector_store.load_error,
        )

    def sync_single_memory(self, trip_id: str, memory_id: str, user_id: str) -> bool:
        """Idempotently index or remove a single memory's embedding in MongoDB and FAISS."""
        if self.database is None:
            return False
        mem_repo, analysis_repo, loc_repo, emb_repo = self._get_repositories()
        memory = mem_repo.find_by_id(memory_id)
        if memory is None or memory.trip_id != trip_id or memory.user_id != user_id:
            return False

        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}
        prev = emb_repo.find_by_memory_id(trip_id, memory_id, user_id)

        text = build_memory_embedding_text(
            memory=memory,
            analysis=analyses.get(memory_id),
            location=locations.get(memory_id),
        )
        if text is None:
            if prev is not None:
                self.vector_store.remove_vector_ids([prev.vector_id])
                emb_repo.delete_by_memory_id(trip_id, memory_id, user_id)
            return False

        text_hash = compute_text_hash(text)
        if (
            prev is not None
            and prev.text_hash == text_hash
            and prev.model_name == self.embedder.model_name
            and self.vector_store.has_vector(prev.vector_id)
        ):
            return False

        self._sync_vector_id_floor(emb_repo)
        vec = self.embedder.embed_texts([text])[0]
        dim = int(vec.shape[0])
        now = datetime.now(timezone.utc)
        vector_id = prev.vector_id if prev is not None else self.vector_store.allocate_vector_id()
        doc = MemoryEmbeddingDocument(
            memory_id=memory_id,
            trip_id=trip_id,
            user_id=user_id,
            vector_id=vector_id,
            model_name=self.embedder.model_name,
            dimension=dim,
            text_hash=text_hash,
            indexed_text=text,
            created_at=prev.created_at if prev is not None else now,
            updated_at=now,
        )
        emb_repo.upsert_embedding(doc)
        self.vector_store.upsert_vectors(
            [
                (
                    vector_id,
                    vec,
                    {
                        "memory_id": memory_id,
                        "trip_id": trip_id,
                        "user_id": user_id,
                        "model_name": self.embedder.model_name,
                    },
                )
            ]
        )
        return True

    def sync_single_memory_safely(self, trip_id: str, memory_id: str, user_id: str) -> None:
        """Best-effort auto-indexing hook that never breaks uploads or metadata updates."""
        try:
            self.sync_single_memory(trip_id, memory_id, user_id)
        except Exception as exc:
            logger.warning(
                "Auto-indexing failed for memory %s in trip %s (%s).",
                memory_id,
                trip_id,
                type(exc).__name__,
            )

    def index_trip(self, trip_id: str, user_id: str) -> IndexTripEmbeddingsResponse:
        """Index or incrementally update a trip's meaningful memories in MongoDB and FAISS."""
        self.trip_service.get_trip(trip_id, user_id)
        mem_repo, analysis_repo, loc_repo, emb_repo = self._get_repositories()
        self._sync_vector_id_floor(emb_repo)

        with trace_operation(
            "embeddings.faiss_index",
            trace_name="embeddings.faiss_index",
            user_id=user_id,
            input_data={"trip_id": trip_id, "operation": "index_trip"},
            metadata={"trip_id": trip_id, "model_name": self.embedder.model_name},
        ) as obs:
            memories = mem_repo.list_by_trip(trip_id, user_id)
            analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
            locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}
            existing_records = {r.memory_id: r for r in emb_repo.list_by_trip(trip_id, user_id)}

            current_memory_ids = {m.id for m in memories if m.id is not None}
            stale_records = [
                rec for mid, rec in existing_records.items() if mid not in current_memory_ids
            ]

            to_encode: list[tuple[MemoryDocument, str, str, MemoryEmbeddingDocument | None]] = []
            skipped_count = 0

            for memory in sorted(memories, key=lambda m: m.id or ""):
                if memory.id is None:
                    continue
                text = build_memory_embedding_text(
                    memory=memory,
                    analysis=analyses.get(memory.id),
                    location=locations.get(memory.id),
                )
                if text is None:
                    skipped_count += 1
                    if memory.id in existing_records:
                        stale_records.append(existing_records[memory.id])
                    continue

                text_hash = compute_text_hash(text)
                prev = existing_records.get(memory.id)
                if (
                    prev is not None
                    and prev.text_hash == text_hash
                    and prev.model_name == self.embedder.model_name
                    and self.vector_store.has_vector(prev.vector_id)
                ):
                    continue
                to_encode.append((memory, text, text_hash, prev))

            removed_count = 0
            if stale_records:
                stale_vids = [rec.vector_id for rec in stale_records]
                self.vector_store.remove_vector_ids(stale_vids)
                for rec in stale_records:
                    if emb_repo.delete_by_memory_id(trip_id, rec.memory_id, user_id):
                        removed_count += 1

            indexed_count = 0
            updated_count = 0

            if to_encode:
                try:
                    vectors = self.embedder.embed_texts([item[1] for item in to_encode])
                except EmbeddingError as exc:
                    record_faiss_indexing("index_trip", "error")
                    obs.record_error(exc)
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=str(exc),
                    ) from exc

                now = datetime.now(timezone.utc)
                faiss_batch: list[tuple[int, Any, dict[str, Any]]] = []
                for idx, (memory, text, text_hash, prev) in enumerate(to_encode):
                    assert memory.id is not None
                    vec = vectors[idx]
                    dim = int(vec.shape[0])
                    vector_id = (
                        prev.vector_id if prev is not None else self.vector_store.allocate_vector_id()
                    )
                    doc = MemoryEmbeddingDocument(
                        memory_id=memory.id,
                        trip_id=trip_id,
                        user_id=user_id,
                        vector_id=vector_id,
                        model_name=self.embedder.model_name,
                        dimension=dim,
                        text_hash=text_hash,
                        indexed_text=text,
                        created_at=prev.created_at if prev is not None else now,
                        updated_at=now,
                    )
                    emb_repo.upsert_embedding(doc)
                    faiss_batch.append(
                        (
                            vector_id,
                            vec,
                            {
                                "memory_id": memory.id,
                                "trip_id": trip_id,
                                "user_id": user_id,
                                "model_name": self.embedder.model_name,
                            },
                        )
                    )
                    if prev is None:
                        indexed_count += 1
                    else:
                        updated_count += 1

                self.vector_store.upsert_vectors(faiss_batch)

            total_vectors = self.vector_store.count_for_trip(user_id=user_id, trip_id=trip_id)
            record_faiss_indexing("index_trip", "success")
            logger.info(
                "Indexed trip %s: new=%d updated=%d skipped=%d removed=%d total_vectors=%d.",
                trip_id,
                indexed_count,
                updated_count,
                skipped_count,
                removed_count,
                total_vectors,
            )
            obs.update(
                output={
                    "indexed_count": indexed_count,
                    "updated_count": updated_count,
                    "skipped_count": skipped_count,
                    "removed_count": removed_count,
                    "total_vectors": total_vectors,
                },
            )
            return IndexTripEmbeddingsResponse(
                trip_id=trip_id,
                model_name=self.embedder.model_name,
                indexed_count=indexed_count,
                updated_count=updated_count,
                skipped_count=skipped_count,
                removed_count=removed_count,
                total_vectors=total_vectors,
            )

    def rebuild_index(self, trip_id: str, user_id: str) -> IndexTripEmbeddingsResponse:
        """Synchronize MongoDB and rebuild the persistent FAISS index cleanly."""
        self.trip_service.get_trip(trip_id, user_id)
        mem_repo, analysis_repo, loc_repo, emb_repo = self._get_repositories()
        self._sync_vector_id_floor(emb_repo)

        with trace_operation(
            "embeddings.faiss_index",
            trace_name="embeddings.faiss_index",
            user_id=user_id,
            input_data={"trip_id": trip_id, "operation": "rebuild_index"},
            metadata={"trip_id": trip_id, "model_name": self.embedder.model_name},
        ) as obs:
            memories = mem_repo.list_by_trip(trip_id, user_id)
            analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
            locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}
            existing_trip_records = {r.memory_id: r for r in emb_repo.list_by_trip(trip_id, user_id)}

            current_ids = {m.id for m in memories if m.id is not None}
            removed_count = 0
            for mid in list(existing_trip_records.keys()):
                if mid not in current_ids:
                    if emb_repo.delete_by_memory_id(trip_id, mid, user_id):
                        removed_count += 1

            now = datetime.now(timezone.utc)
            valid_memories: list[tuple[MemoryDocument, str, str, MemoryEmbeddingDocument | None]] = []
            skipped_count = 0
            for memory in sorted(memories, key=lambda m: m.id or ""):
                if memory.id is None:
                    continue
                text = build_memory_embedding_text(
                    memory=memory,
                    analysis=analyses.get(memory.id),
                    location=locations.get(memory.id),
                )
                if text is None:
                    skipped_count += 1
                    if memory.id in existing_trip_records:
                        if emb_repo.delete_by_memory_id(trip_id, memory.id, user_id):
                            removed_count += 1
                    continue
                valid_memories.append(
                    (memory, text, compute_text_hash(text), existing_trip_records.get(memory.id))
                )

            if valid_memories:
                try:
                    vectors = self.embedder.embed_texts([item[1] for item in valid_memories])
                except EmbeddingError as exc:
                    record_faiss_indexing("rebuild_index", "error")
                    obs.record_error(exc)
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=str(exc),
                    ) from exc

                for idx, (memory, text, text_hash, prev) in enumerate(valid_memories):
                    assert memory.id is not None
                    dim = int(vectors[idx].shape[0])
                    vid = (
                        prev.vector_id if prev is not None else self.vector_store.allocate_vector_id()
                    )
                    emb_repo.upsert_embedding(
                        MemoryEmbeddingDocument(
                            memory_id=memory.id,
                            trip_id=trip_id,
                            user_id=user_id,
                            vector_id=vid,
                            model_name=self.embedder.model_name,
                            dimension=dim,
                            text_hash=text_hash,
                            indexed_text=text,
                            created_at=prev.created_at if prev is not None else now,
                            updated_at=now,
                        )
                    )

            all_records = emb_repo.list_all()
            if not all_records:
                self.vector_store.rebuild([])
            else:
                try:
                    all_vectors = self.embedder.embed_texts([rec.indexed_text for rec in all_records])
                except EmbeddingError as exc:
                    record_faiss_indexing("rebuild_index", "error")
                    obs.record_error(exc)
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=str(exc),
                    ) from exc
                rebuild_items = [
                    (
                        rec.vector_id,
                        all_vectors[idx],
                        {
                            "memory_id": rec.memory_id,
                            "trip_id": rec.trip_id,
                            "user_id": rec.user_id,
                            "model_name": rec.model_name,
                        },
                    )
                    for idx, rec in enumerate(all_records)
                ]
                self.vector_store.rebuild(rebuild_items)

            total_vectors = self.vector_store.count_for_trip(user_id=user_id, trip_id=trip_id)
            record_faiss_indexing("rebuild_index", "success")
            obs.update(
                output={
                    "indexed_count": len(valid_memories),
                    "skipped_count": skipped_count,
                    "removed_count": removed_count,
                    "total_vectors": total_vectors,
                },
            )
            return IndexTripEmbeddingsResponse(
                trip_id=trip_id,
                model_name=self.embedder.model_name,
                indexed_count=len(valid_memories),
                updated_count=0,
                skipped_count=skipped_count,
                removed_count=removed_count,
                total_vectors=total_vectors,
            )

    def delete_memory_embedding(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> None:
        """Delete a single memory's embedding from MongoDB and FAISS."""
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        _, _, _, emb_repo = self._get_repositories()
        record = emb_repo.find_by_memory_id(trip_id, memory_id, user_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory embedding not found.",
            )
        self.vector_store.remove_vector_ids([record.vector_id])
        emb_repo.delete_by_memory_id(trip_id, memory_id, user_id)

    def search_trip(
        self,
        trip_id: str,
        user_id: str,
        query: str,
        top_k: int = 5,
    ) -> SemanticSearchResponse:
        """Search a trip's indexed memories using a natural-language query."""
        self.trip_service.get_trip(trip_id, user_id)
        mem_repo, analysis_repo, loc_repo, emb_repo = self._get_repositories()

        search_start = time.perf_counter()
        min_score = self.settings.semantic_search_min_score
        with trace_operation(
            "embeddings.semantic_retrieval",
            as_type="retriever",
            user_id=user_id,
            input_data={"trip_id": trip_id, "query": query, "top_k": top_k},
            metadata={"trip_id": trip_id, "model_name": self.embedder.model_name},
        ) as obs:
            if not self.vector_store.is_available:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=self.vector_store.load_error or "FAISS vector index is unavailable.",
                )

            memories = mem_repo.list_by_trip(trip_id, user_id)
            emb_list = emb_repo.list_by_trip(trip_id, user_id)
            faiss_count = self.vector_store.count_for_trip(user_id=user_id, trip_id=trip_id)

            if not memories:
                record_semantic_search("success", time.perf_counter() - search_start, result_count=0)
                return SemanticSearchResponse(
                    trip_id=trip_id,
                    query=query,
                    model_name=self.embedder.model_name,
                    top_k=top_k,
                    total_results=0,
                    results=[],
                    searched_at=datetime.now(timezone.utc),
                    diagnostic_status="no_memories",
                    indexed_memories=0,
                    total_memories=0,
                    min_score=min_score,
                )

            if faiss_count == 0:
                diag = "index_out_of_sync" if len(emb_list) > 0 else "missing_embeddings"
                record_semantic_search("success", time.perf_counter() - search_start, result_count=0)
                return SemanticSearchResponse(
                    trip_id=trip_id,
                    query=query,
                    model_name=self.embedder.model_name,
                    top_k=top_k,
                    total_results=0,
                    results=[],
                    searched_at=datetime.now(timezone.utc),
                    diagnostic_status=diag,
                    indexed_memories=len(emb_list),
                    total_memories=len(memories),
                    min_score=min_score,
                )

            try:
                q_vec = self.embedder.embed_texts([query])[0]
            except EmbeddingError as exc:
                record_semantic_search("error", time.perf_counter() - search_start)
                obs.record_error(exc)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=str(exc),
                ) from exc

            # Over-fetch slightly so deleted/stale records don't starve valid top_k matches
            search_k = min(faiss_count, max(top_k * 2, top_k + 5))
            raw_hits = self.vector_store.search(
                query_vector=q_vec,
                user_id=user_id,
                trip_id=trip_id,
                top_k=search_k,
            )

            memories_by_id = {m.id: m for m in memories if m.id is not None}
            analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
            locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}
            emb_records = {r.memory_id: r for r in emb_list}

            hits: list[SemanticSearchHit] = []
            for _, score, meta in raw_hits:
                if float(score) < min_score:
                    continue
                mid = str(meta.get("memory_id") or "")
                memory = memories_by_id.get(mid)
                emb_rec = emb_records.get(mid)
                if memory is None or emb_rec is None:
                    continue

                capture_date, _, _ = resolve_effective_timestamp(memory)
                analysis = analyses.get(mid)
                ai_caption: str | None = None
                if analysis and analysis.result:
                    raw_cap = analysis.result.get("caption")
                    if isinstance(raw_cap, str) and raw_cap.strip():
                        ai_caption = raw_cap.strip()

                user_caption = (
                    memory.caption.strip()
                    if memory.caption and memory.caption.strip()
                    else None
                )
                loc = locations.get(mid)
                loc_name = loc.location_name if loc and loc.location_name else None

                hits.append(
                    SemanticSearchHit(
                        memory_id=mid,
                        trip_id=trip_id,
                        memory_type=memory.memory_type,
                        score=round(float(score), 4),
                        matched_text=emb_rec.indexed_text,
                        caption=user_caption or ai_caption,
                        ai_caption=ai_caption,
                        title=memory.title,
                        original_filename=memory.original_filename,
                        capture_date=capture_date,
                        trip_day_number=memory.trip_day_number,
                        trip_day_date=memory.trip_day_date,
                        thumbnail_url=_safe_thumbnail_url(trip_id, memory),
                        location_name=loc_name,
                    )
                )
                if len(hits) >= top_k:
                    break

            diag = "ok" if hits else "no_relevant_results"
            record_semantic_search("success", time.perf_counter() - search_start, result_count=len(hits))
            obs.update(output={"total_results": len(hits), "diagnostic_status": diag})
            return SemanticSearchResponse(
                trip_id=trip_id,
                query=query,
                model_name=self.embedder.model_name,
                top_k=top_k,
                total_results=len(hits),
                results=hits,
                searched_at=datetime.now(timezone.utc),
                diagnostic_status=diag,
                indexed_memories=len(emb_list),
                total_memories=len(memories),
                min_score=min_score,
            )
