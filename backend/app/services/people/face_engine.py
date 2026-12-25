"""Local face detection and ArcFace embedding engine powered by InsightFace + ONNXRuntime."""

import logging
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Protocol

import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DetectedFace:
    """Represents a single detected face with bounding box, normalized embedding, and JPEG crop."""

    bbox: list[float]
    det_score: float
    embedding: list[float]
    crop_bytes: bytes


class FaceEngine(Protocol):
    """Protocol for local face detection & embedding extraction."""

    def detect_faces(self, image_path: Path) -> list[DetectedFace]:
        """Detect faces in an image file and return normalized embeddings + face crops."""
        ...


class InsightFaceEngine:
    """Lazy-loaded local InsightFace (RetinaFace + ArcFace) CPU inference engine.

    Note: The `insightface` library is MIT-licensed; pretrained `buffalo_l` model weights
    are subject to InsightFace's non-commercial research license unless commercially licensed.
    All processing runs strictly locally without sending images or embeddings to external LLMs.
    """

    def __init__(
        self,
        model_name: str = "buffalo_l",
        min_det_score: float = 0.55,
        min_size_px: int = 28,
    ) -> None:
        self.model_name = model_name
        self.min_det_score = min_det_score
        self.min_size_px = min_size_px
        self._app = None

    def _get_app(self):
        if self._app is None:
            from insightface.app import FaceAnalysis

            app = FaceAnalysis(
                name=self.model_name,
                providers=["CPUExecutionProvider"],
            )
            app.prepare(ctx_id=-1, det_size=(640, 640))
            self._app = app
            logger.info("Initialized local InsightFace model '%s' on CPU.", self.model_name)
        return self._app

    def detect_faces(self, image_path: Path) -> list[DetectedFace]:
        """Detect all faces in `image_path`, extract padded crops, and compute L2 embeddings."""
        if not image_path.exists() or not image_path.is_file():
            return []

        try:
            with Image.open(image_path) as img:
                oriented = ImageOps.exif_transpose(img).convert("RGB")
                rgb = np.asarray(oriented)
        except OSError:
            return []

        height, width = rgb.shape[:2]
        if height < self.min_size_px or width < self.min_size_px:
            return []

        bgr = rgb[:, :, ::-1].copy()
        app = self._get_app()
        faces = app.get(bgr)

        results: list[DetectedFace] = []
        for face in faces:
            det_score = float(getattr(face, "det_score", 0.0))
            if det_score < self.min_det_score:
                continue

            bbox_arr = getattr(face, "bbox", None)
            emb_arr = getattr(face, "normed_embedding", None)
            if emb_arr is None:
                emb_arr = getattr(face, "embedding", None)
            if bbox_arr is None or emb_arr is None:
                continue

            x1, y1, x2, y2 = [float(v) for v in bbox_arr[:4]]
            box_w = x2 - x1
            box_h = y2 - y1
            if box_w < self.min_size_px or box_h < self.min_size_px:
                continue

            vec = np.asarray(emb_arr, dtype=np.float32)
            norm = float(np.linalg.norm(vec))
            if norm <= 1e-8:
                continue
            vec = vec / norm

            # Extract padded square-ish JPEG thumbnail crop for UI display
            pad_x = box_w * 0.22
            pad_y = box_h * 0.22
            cx1 = max(0, int(round(x1 - pad_x)))
            cy1 = max(0, int(round(y1 - pad_y)))
            cx2 = min(width, int(round(x2 + pad_x)))
            cy2 = min(height, int(round(y2 + pad_y)))
            crop_pil = Image.fromarray(rgb[cy1:cy2, cx1:cx2])
            crop_pil.thumbnail((256, 256), Image.Resampling.LANCZOS)
            buf = BytesIO()
            crop_pil.save(buf, format="JPEG", quality=88, optimize=True)

            results.append(
                DetectedFace(
                    bbox=[round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
                    det_score=round(det_score, 4),
                    embedding=[float(x) for x in vec.tolist()],
                    crop_bytes=buf.getvalue(),
                )
            )

        return results
