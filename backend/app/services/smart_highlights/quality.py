"""OpenCV-based photo quality assessment for Smart Memory Highlights."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.services.media.storage import resolve_safe_path


@dataclass(slots=True)
class PhotoQualityResult:
    """Normalized quality score (0-100) and component breakdown."""

    quality_score: float
    sharpness_score: float
    resolution_score: float
    exposure_score: float
    usability_score: float
    laplacian_variance: float
    width: int
    height: int
    is_readable: bool
    reasons: list[str]

    def to_breakdown_dict(self) -> dict[str, Any]:
        """Serialize breakdown fields for persistence and API responses."""
        return {
            "sharpness_score": round(self.sharpness_score, 2),
            "resolution_score": round(self.resolution_score, 2),
            "exposure_score": round(self.exposure_score, 2),
            "usability_score": round(self.usability_score, 2),
            "laplacian_variance": round(self.laplacian_variance, 2),
            "width": self.width,
            "height": self.height,
            "is_readable": self.is_readable,
        }


def _score_exposure(mean_luma: float) -> float:
    """Score brightness/exposure on 0-100 without rejecting dark/artistic photos."""
    if 70.0 <= mean_luma <= 190.0:
        return 100.0
    if mean_luma < 70.0:
        # Smoothly scale down for dark/night shots while keeping a 35-point floor.
        return max(35.0, round(35.0 + (mean_luma / 70.0) * 65.0, 2))
    # Bright / overexposed side (190..255)
    return max(35.0, round(100.0 - ((mean_luma - 190.0) / 65.0) * 65.0, 2))


def _score_usability(width: int, height: int, std_luma: float) -> float:
    """Score basic image usability without penalizing portrait orientation."""
    if width <= 0 or height <= 0:
        return 0.0
    score = 100.0
    if min(width, height) < 32:
        score -= 40.0
    aspect = max(width, height) / min(width, height)
    if aspect > 5.0:
        score -= 30.0
    if std_luma < 2.0:
        # Nearly solid/blank frame
        score -= 40.0
    return max(0.0, min(100.0, round(score, 2)))


def assess_photo_quality(
    upload_root: Path,
    storage_path: str | None,
    blur_variance_reference: float = 300.0,
    resolution_megapixels_reference: float = 4.0,
) -> PhotoQualityResult:
    """Assess photo sharpness, resolution, exposure, and usability using OpenCV.

    Never modifies original image files and handles corrupt/missing files safely.
    """
    if not storage_path:
        return PhotoQualityResult(
            quality_score=0.0,
            sharpness_score=0.0,
            resolution_score=0.0,
            exposure_score=0.0,
            usability_score=0.0,
            laplacian_variance=0.0,
            width=0,
            height=0,
            is_readable=False,
            reasons=["Image file path is missing."],
        )

    parts = [part for part in Path(storage_path).parts if part not in ("", ".")]
    try:
        resolved = resolve_safe_path(upload_root, *parts)
    except Exception:
        resolved = None

    if resolved is None or not resolved.is_file():
        return PhotoQualityResult(
            quality_score=0.0,
            sharpness_score=0.0,
            resolution_score=0.0,
            exposure_score=0.0,
            usability_score=0.0,
            laplacian_variance=0.0,
            width=0,
            height=0,
            is_readable=False,
            reasons=["Image file is missing on disk."],
        )

    import cv2

    image = cv2.imread(str(resolved), cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        return PhotoQualityResult(
            quality_score=0.0,
            sharpness_score=0.0,
            resolution_score=0.0,
            exposure_score=0.0,
            usability_score=0.0,
            laplacian_variance=0.0,
            width=0,
            height=0,
            is_readable=False,
            reasons=["Image file is unreadable or corrupt."],
        )

    height, width = int(image.shape[0]), int(image.shape[1])
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sharpness_score = min(100.0, round((laplacian_var / blur_variance_reference) * 100.0, 2))

    megapixels = (width * height) / 1_000_000.0
    # Give readable small images a modest proportional floor while scaling to reference MP.
    resolution_score = min(
        100.0,
        max(15.0, round((megapixels / resolution_megapixels_reference) * 100.0, 2)),
    )

    mean_luma = float(np.mean(gray))
    std_luma = float(np.std(gray))
    exposure_score = _score_exposure(mean_luma)
    usability_score = _score_usability(width, height, std_luma)

    quality_score = round(
        0.40 * sharpness_score
        + 0.30 * resolution_score
        + 0.20 * exposure_score
        + 0.10 * usability_score,
        2,
    )
    quality_score = max(0.0, min(100.0, quality_score))

    reasons: list[str] = []
    if sharpness_score >= 70.0:
        reasons.append("High image clarity")
    elif sharpness_score < 25.0:
        reasons.append("Soft focus or motion blur")

    if resolution_score >= 75.0:
        reasons.append("High resolution")
    if exposure_score >= 85.0:
        reasons.append("Well-balanced exposure")

    return PhotoQualityResult(
        quality_score=quality_score,
        sharpness_score=sharpness_score,
        resolution_score=resolution_score,
        exposure_score=exposure_score,
        usability_score=usability_score,
        laplacian_variance=round(laplacian_var, 2),
        width=width,
        height=height,
        is_readable=True,
        reasons=reasons,
    )
