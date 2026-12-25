"""HuggingFace Sentence Transformers embedder and memory text extraction."""

import hashlib
import logging
import re
from typing import Protocol

import numpy as np

from app.core.config import Settings
from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
from app.models.location import MemoryLocationDocument
from app.models.memory import MemoryDocument
from app.utils.metrics import record_embedding_generation
from app.utils.observability import trace_operation

logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """Raised when SentenceTransformer initialization or encoding fails."""


class TextEmbedder(Protocol):
    """Protocol for text embedding providers (real SentenceTransformer or test double)."""

    model_name: str

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Return L2-normalized float32 embeddings of shape `(len(texts), dim)`."""


def _normalize_vectors(vectors: np.ndarray) -> np.ndarray:
    """L2-normalize embedding vectors to float32 for cosine-similarity inner-product search."""
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return arr / norms


def compute_text_hash(text: str) -> str:
    """Compute a deterministic SHA-256 hash of normalized memory text."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def is_meaningful_text(value: str | None) -> bool:
    """Return True when text contains meaningful words rather than blank/gibberish input."""
    if not value:
        return False
    cleaned = value.strip()
    if len(cleaned) < 2 or not re.search(r"[A-Za-z0-9]", cleaned):
        return False
    alnum = [ch for ch in cleaned if ch.isalnum()]
    if len(alnum) < 2:
        return False
    # Filter obvious single-word keyboard-mash strings like ",rlgrgmrgmgmr"
    words = [w for w in re.split(r"\s+", cleaned) if any(c.isalnum() for c in w)]
    if len(words) == 1:
        token = re.sub(r"[^a-zA-Z]", "", words[0]).lower()
        if len(token) >= 9:
            vowels = sum(1 for c in token if c in "aeiou")
            if vowels == 0 or (vowels / len(token)) < 0.15:
                return False
    return True


def build_memory_embedding_text(
    memory: MemoryDocument,
    analysis: ImageAnalysisDocument | None,
    location: MemoryLocationDocument | None,
) -> str | None:
    """Build meaningful searchable text from user caption, note, AI analysis, and location.

    Returns None when no meaningful text exists (never embeds only filename or gibberish).
    """
    parts: list[str] = []
    seen_lower: set[str] = set()

    def _add(text: str | None, prefix: str | None = None) -> None:
        if not text:
            return
        cleaned = text.strip()
        if not cleaned or not is_meaningful_text(cleaned):
            return
        entry = f"{prefix}: {cleaned}" if prefix else cleaned
        key = cleaned.lower()
        if key in seen_lower:
            return
        seen_lower.add(key)
        parts.append(entry)

    # 1. User-provided caption (primary description for uploaded photos & videos)
    _add(memory.caption)

    # 2. Title & personal note (skip meaningless noise)
    _add(memory.title)
    _add(memory.note_text)

    # 3. Groq Vision analysis outputs
    if analysis is not None and analysis.status == AnalysisStatus.COMPLETED and analysis.result:
        res = analysis.result
        _add(res.get("caption") if isinstance(res.get("caption"), str) else None)
        _add(res.get("scene_description") if isinstance(res.get("scene_description"), str) else None)
        for list_key, prefix in (
            ("buildings_and_landmarks", "Landmarks"),
            ("natural_elements", "Nature"),
            ("activities", "Activities"),
            ("objects_detected", "Objects"),
        ):
            items = res.get(list_key)
            if isinstance(items, list):
                cleaned_items = [str(item).strip() for item in items if str(item).strip()]
                if cleaned_items:
                    label_text = f"{prefix}: {', '.join(cleaned_items)}"
                    if label_text.lower() not in seen_lower:
                        seen_lower.add(label_text.lower())
                        parts.append(label_text)

        possible_loc = res.get("possible_location")
        conf = str(res.get("confidence") or "").strip().lower()
        if (
            isinstance(possible_loc, str)
            and possible_loc.strip()
            and conf in ("high", "medium")
            and "unknown" not in possible_loc.lower()
            and "uncertain" not in possible_loc.lower()
        ):
            _add(possible_loc, prefix="Possible location")

    # 4. Verified / manual location metadata
    if location is not None and location.location_name and location.location_name.strip():
        _add(location.location_name, prefix="Location")

    combined = " | ".join(parts).strip()
    if not combined or not re.search(r"[A-Za-z0-9]", combined):
        return None
    return combined


class SentenceTransformerEmbedder:
    """Lazy-loading wrapper around `sentence_transformers.SentenceTransformer`."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model_name = settings.embedding_model_name
        self._model = None

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as exc:
            logger.warning("sentence-transformers unavailable (%s).", type(exc).__name__)
            raise EmbeddingError(
                f"Embedding library sentence-transformers is unavailable ({type(exc).__name__})."
            ) from exc

        token = (self.settings.huggingface_api_token or "").strip()
        if not token or token == "your_huggingface_api_token_here":
            token = None

        try:
            self._model = SentenceTransformer(self.model_name, token=token)
            logger.info("Loaded HuggingFace embedding model '%s'.", self.model_name)
        except Exception as exc:
            logger.warning(
                "Failed to load HuggingFace embedding model '%s' (%s).",
                self.model_name,
                type(exc).__name__,
            )
            raise EmbeddingError(
                f"Failed to initialize embedding model '{self.model_name}' ({type(exc).__name__})."
            ) from exc
        return self._model

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Encode a list of non-empty strings into normalized float32 vectors."""
        if not texts:
            return np.empty((0, 0), dtype=np.float32)
        cleaned_texts = [t.strip() for t in texts]
        if any(not t for t in cleaned_texts):
            raise EmbeddingError("Cannot generate embeddings for empty text input.")

        with trace_operation(
            "embeddings.generate",
            as_type="embedding",
            model=self.model_name,
            input_data={"text_count": len(cleaned_texts)},
            metadata={"model_name": self.model_name, "text_count": len(cleaned_texts)},
        ) as obs:
            model = self._load_model()
            try:
                raw = model.encode(
                    cleaned_texts,
                    convert_to_numpy=True,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
            except Exception as exc:
                record_embedding_generation("error", count=1)
                logger.warning("Embedding encoding failed (%s).", type(exc).__name__)
                err = EmbeddingError(
                    f"Failed to generate embeddings ({type(exc).__name__})."
                )
                obs.record_error(err)
                raise err from exc

            vectors = _normalize_vectors(raw)
            if vectors.size == 0 or vectors.shape[0] != len(cleaned_texts):
                record_embedding_generation("error", count=1)
                err = EmbeddingError("Embedding model returned an empty or mismatched output.")
                obs.record_error(err)
                raise err

            record_embedding_generation("success", count=len(cleaned_texts))
            logger.info(
                "Generated %d embedding(s) with dim=%d using '%s'.",
                int(vectors.shape[0]),
                int(vectors.shape[1]),
                self.model_name,
            )
            obs.update(
                output={"vector_count": int(vectors.shape[0]), "dimension": int(vectors.shape[1])},
            )
            return vectors
