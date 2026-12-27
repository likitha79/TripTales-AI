"""Persistent FAISS vector store with user/trip isolation and MongoDB synchronization."""

import json
import logging
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import Depends

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


def _load_faiss():
    """Import FAISS lazily so startup and non-search routes stay lightweight."""
    import faiss

    return faiss


class FaissVectorStore:
    """Thread-safe persistent FAISS `IndexIDMap2(IndexFlatIP)` store."""

    def __init__(self, index_dir: Path) -> None:
        self.index_dir = Path(index_dir)
        self.index_path = self.index_dir / "memories.faiss"
        self.meta_path = self.index_dir / "metadata.json"
        self._lock = threading.RLock()
        self._index: Any | None = None
        self._dimension: int | None = None
        self._next_vector_id: int = 1
        self._records: dict[int, dict[str, Any]] = {}
        self.load_error: str | None = None
        self._index_loaded: bool = False
        self._load_metadata()

    def _load_metadata(self) -> None:
        with self._lock:
            self.load_error = None
            if self.meta_path.exists():
                try:
                    raw = json.loads(self.meta_path.read_text(encoding="utf-8"))
                    self._dimension = raw.get("dimension")
                    self._next_vector_id = int(raw.get("next_vector_id", 1))
                    self._records = {
                        int(k): v for k, v in (raw.get("records") or {}).items()
                    }
                except (OSError, ValueError, TypeError) as exc:
                    self.load_error = f"Failed to read FAISS metadata ({type(exc).__name__})."
                    logger.warning("%s", self.load_error)
                    self._dimension = None
                    self._next_vector_id = 1
                    self._records = {}

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self._index_loaded:
                return
            self._index_loaded = True
            if self.index_path.exists() and self._records:
                try:
                    faiss = _load_faiss()
                    loaded = faiss.read_index(str(self.index_path))
                    if isinstance(loaded, faiss.IndexIDMap2):
                        self._index = loaded
                    else:
                        self._index = faiss.IndexIDMap2(loaded)
                    self._dimension = int(self._index.d)
                    logger.info(
                        "Loaded FAISS index from %s (ntotal=%d, dim=%d, records=%d).",
                        self.index_path,
                        int(self._index.ntotal),
                        self._dimension,
                        len(self._records),
                    )
                except Exception as exc:
                    self.load_error = f"Failed to load FAISS index ({type(exc).__name__})."
                    logger.warning("%s", self.load_error)
                    self._index = None

    def _load(self) -> None:
        self._load_metadata()
        self._index_loaded = False
        self._ensure_loaded()

    def _persist(self) -> None:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        if self._index is not None:
            faiss = _load_faiss()
            tmp_index = self.index_dir / "memories.faiss.tmp"
            faiss.write_index(self._index, str(tmp_index))
            tmp_index.replace(self.index_path)

        payload = {
            "dimension": self._dimension,
            "next_vector_id": self._next_vector_id,
            "records": {str(k): v for k, v in self._records.items()},
        }
        tmp_meta = self.index_dir / "metadata.json.tmp"
        tmp_meta.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_meta.replace(self.meta_path)

    def _ensure_index(self, dimension: int) -> None:
        self._ensure_loaded()
        if self._index is None:
            faiss = _load_faiss()
            self._dimension = dimension
            self._index = faiss.IndexIDMap2(faiss.IndexFlatIP(dimension))
        elif self._dimension != dimension:
            raise ValueError(
                f"Embedding dimension mismatch: expected {self._dimension}, got {dimension}."
            )

    def ensure_next_vector_id(self, min_next_id: int) -> None:
        """Advance `_next_vector_id` so new IDs never collide with persisted MongoDB records."""
        with self._lock:
            if min_next_id > self._next_vector_id:
                self._next_vector_id = int(min_next_id)

    def has_vector(self, vector_id: int) -> bool:
        """Return True if the vector ID is tracked in metadata and FAISS index is non-empty."""
        with self._lock:
            self._ensure_loaded()
            return (
                self._index is not None
                and self._index.ntotal > 0
                and int(vector_id) in self._records
            )

    def allocate_vector_id(self) -> int:
        """Allocate a monotonically increasing 64-bit integer ID for FAISS."""
        with self._lock:
            vid = self._next_vector_id
            self._next_vector_id += 1
            return vid

    @property
    def total_vectors(self) -> int:
        """Return total vectors currently stored in the FAISS index."""
        with self._lock:
            self._ensure_loaded()
            if self._index is None:
                return 0
            return int(self._index.ntotal)

    @property
    def is_available(self) -> bool:
        """Return True when the FAISS store did not hit a fatal load error."""
        return self.load_error is None

    def count_for_trip(self, user_id: str, trip_id: str) -> int:
        """Count live indexed vectors belonging to a specific user and trip."""
        with self._lock:
            self._ensure_loaded()
            if self._index is None or self._index.ntotal == 0:
                return 0
            return sum(
                1
                for rec in self._records.values()
                if rec.get("user_id") == user_id and rec.get("trip_id") == trip_id
            )

    def upsert_vectors(
        self,
        items: list[tuple[int, np.ndarray, dict[str, Any]]],
    ) -> None:
        """Add or update normalized vectors and metadata in FAISS and persist to disk."""
        if not items:
            return
        with self._lock:
            first_vec = np.asarray(items[0][1], dtype=np.float32).reshape(-1)
            self._ensure_index(int(first_vec.shape[0]))
            assert self._index is not None

            ids_to_remove = [vid for vid, _, _ in items if vid in self._records]
            if ids_to_remove:
                self._index.remove_ids(np.asarray(ids_to_remove, dtype=np.int64))

            ids_arr = np.asarray([vid for vid, _, _ in items], dtype=np.int64)
            vecs_arr = np.vstack(
                [np.asarray(vec, dtype=np.float32).reshape(1, -1) for _, vec, _ in items]
            )
            self._index.add_with_ids(vecs_arr, ids_arr)
            for vid, _, meta in items:
                self._records[int(vid)] = dict(meta)
                if int(vid) >= self._next_vector_id:
                    self._next_vector_id = int(vid) + 1
            self._persist()

    def remove_vector_ids(self, vector_ids: list[int]) -> int:
        """Remove vector IDs from FAISS and metadata, persisting the updated index."""
        if not vector_ids:
            return 0
        with self._lock:
            existing = [int(vid) for vid in vector_ids if int(vid) in self._records]
            if not existing:
                return 0
            self._ensure_loaded()
            if self._index is not None and self._index.ntotal > 0:
                self._index.remove_ids(np.asarray(existing, dtype=np.int64))
            for vid in existing:
                self._records.pop(vid, None)
            self._persist()
            return len(existing)

    def remove_trip_vectors(self, user_id: str, trip_id: str) -> int:
        """Remove all vectors belonging to a specific user and trip, persisting the index."""
        with self._lock:
            vids = [
                vid
                for vid, rec in self._records.items()
                if rec.get("user_id") == user_id and rec.get("trip_id") == trip_id
            ]
        if not vids:
            return 0
        return self.remove_vector_ids(vids)

    def rebuild(
        self,
        items: list[tuple[int, np.ndarray, dict[str, Any]]],
    ) -> int:
        """Rebuild the entire FAISS index from scratch and persist atomically."""
        with self._lock:
            self._records = {}
            if not items:
                self._index = None
                self._dimension = None
                self._persist()
                return 0

            first_vec = np.asarray(items[0][1], dtype=np.float32).reshape(-1)
            dim = int(first_vec.shape[0])
            faiss = _load_faiss()
            self._dimension = dim
            self._index = faiss.IndexIDMap2(faiss.IndexFlatIP(dim))
            self._index_loaded = True

            ids_arr = np.asarray([vid for vid, _, _ in items], dtype=np.int64)
            vecs_arr = np.vstack(
                [np.asarray(vec, dtype=np.float32).reshape(1, -1) for _, vec, _ in items]
            )
            self._index.add_with_ids(vecs_arr, ids_arr)
            for vid, _, meta in items:
                self._records[int(vid)] = dict(meta)
                if int(vid) >= self._next_vector_id:
                    self._next_vector_id = int(vid) + 1
            self._persist()
            return int(self._index.ntotal)

    def search(
        self,
        query_vector: np.ndarray,
        user_id: str,
        trip_id: str,
        top_k: int,
    ) -> list[tuple[int, float, dict[str, Any]]]:
        """Search FAISS using normalized cosine similarity, strictly filtered to user & trip."""
        with self._lock:
            self._ensure_loaded()
            if self._index is None or self._index.ntotal == 0:
                return []
            candidate_ids = [
                vid
                for vid, rec in self._records.items()
                if rec.get("user_id") == user_id and rec.get("trip_id") == trip_id
            ]
            if not candidate_ids:
                return []

            q = np.asarray(query_vector, dtype=np.float32).reshape(1, -1)
            if self._dimension is not None and q.shape[1] != self._dimension:
                raise ValueError(
                    f"Query dimension mismatch: expected {self._dimension}, got {q.shape[1]}."
                )

            # Filter strictly to the authenticated user & selected trip.
            # Over-fetch if needed when scanning without selector support, otherwise use IDSelectorBatch.
            k = min(top_k, len(candidate_ids))
            results: list[tuple[int, float, dict[str, Any]]] = []
            try:
                faiss = _load_faiss()
                selector = faiss.IDSelectorBatch(np.asarray(candidate_ids, dtype=np.int64))
                params = faiss.SearchParameters(sel=selector)
                scores, ids = self._index.search(q, k, params=params)
                for score, raw_id in zip(scores[0], ids[0]):
                    vid = int(raw_id)
                    if vid < 0:
                        continue
                    meta = self._records.get(vid)
                    if meta is None:
                        continue
                    if meta.get("user_id") != user_id or meta.get("trip_id") != trip_id:
                        continue
                    results.append((vid, float(score), dict(meta)))
            except Exception as exc:
                logger.warning("FAISS selector search fallback triggered (%s).", type(exc).__name__)
                fetch_k = min(int(self._index.ntotal), max(top_k * 4, 20))
                while True:
                    scores, ids = self._index.search(q, fetch_k)
                    results = []
                    for score, raw_id in zip(scores[0], ids[0]):
                        vid = int(raw_id)
                        if vid < 0:
                            continue
                        meta = self._records.get(vid)
                        if meta is None:
                            continue
                        if meta.get("user_id") != user_id or meta.get("trip_id") != trip_id:
                            continue
                        results.append((vid, float(score), dict(meta)))
                        if len(results) >= top_k:
                            break
                    if len(results) >= top_k or fetch_k >= int(self._index.ntotal):
                        break
                    fetch_k = min(int(self._index.ntotal), fetch_k * 2)
            return results


@lru_cache
def _cached_vector_store(index_dir: str) -> FaissVectorStore:
    return FaissVectorStore(index_dir=Path(index_dir))


def get_faiss_vector_store(
    settings: Settings = Depends(get_settings),
) -> FaissVectorStore:
    """Provide a cached persistent FaissVectorStore."""
    return _cached_vector_store(str(settings.faiss_index_root_path))
