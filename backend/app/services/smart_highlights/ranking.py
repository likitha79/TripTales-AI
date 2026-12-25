"""Scene importance, diversity, and deterministic ranking for Smart Memory Highlights."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
from app.models.memory import MemoryDocument, MemoryType
from app.schemas.trip import TripResponse
from app.services.organization.organizer import (
    categorize_memory,
    detect_exact_duplicates,
    resolve_effective_timestamp,
)
from app.services.smart_highlights.quality import PhotoQualityResult, assess_photo_quality

_UNCERTAIN_PHRASES = (
    "uncertain",
    "unclear",
    "cannot be determined",
    "cannot determine",
    "unknown",
    "not enough",
    "insufficient",
    "ambiguous",
    "unsure",
)


@dataclass(slots=True)
class RankedPhotoCandidate:
    """Intermediate scored photo candidate before/after diversity selection."""

    memory: MemoryDocument
    day_number: int
    travel_date: date
    category: str
    location_label: str
    caption_key: str
    quality: PhotoQualityResult
    scene_importance_score: float
    metadata_score: float
    diversity_score: float
    final_score: float
    reasons: list[str]
    is_recommended: bool = False


def score_scene_importance(
    analysis: ImageAnalysisDocument | None,
) -> tuple[float, list[str]]:
    """Score scene importance (0-100) from existing Groq Vision results without API calls."""
    if analysis is None or analysis.status != AnalysisStatus.COMPLETED or not analysis.result:
        return 35.0, ["No AI scene analysis available; ranked using image quality and metadata"]

    res = analysis.result
    confidence = str(res.get("confidence", "medium")).lower()
    conf_multiplier = {"high": 1.0, "medium": 0.75, "low": 0.5}.get(confidence, 0.75)

    uncertainty = str(res.get("uncertainty_notes") or "").lower()
    is_uncertain = any(phrase in uncertainty for phrase in _UNCERTAIN_PHRASES)

    score = 25.0
    reasons: list[str] = []

    landmarks = res.get("buildings_and_landmarks") or []
    if isinstance(landmarks, list) and landmarks:
        landmark_bonus = min(25.0, len(landmarks) * 12.5) * conf_multiplier
        if is_uncertain:
            landmark_bonus *= 0.6
        score += landmark_bonus
        if confidence == "high" and not is_uncertain:
            reasons.append("Unique landmark")
        else:
            reasons.append("Notable architectural or landmark scene")

    natural = res.get("natural_elements") or []
    if isinstance(natural, list) and natural:
        score += min(20.0, len(natural) * 7.0)
        reasons.append("Representative nature scene")

    activities = res.get("activities") or []
    if isinstance(activities, list) and activities:
        score += min(15.0, len(activities) * 7.5)
        reasons.append("Distinctive travel activity")

    possible_loc = res.get("possible_location")
    if isinstance(possible_loc, str) and possible_loc.strip() and confidence == "high" and not is_uncertain:
        score += 10.0

    objects = res.get("objects_detected") or []
    scene_desc = str(res.get("scene_description") or "")
    if (isinstance(objects, list) and len(objects) >= 2) or len(scene_desc) >= 40:
        score += 5.0

    return max(0.0, min(100.0, round(score, 2))), reasons


def score_metadata_completeness(memory: MemoryDocument) -> tuple[float, list[str]]:
    """Score EXIF capture timestamp, GPS, and camera metadata completeness (0-100)."""
    score = 0.0
    has_dt = bool(memory.metadata.get("captured_at"))
    has_gps = isinstance(memory.metadata.get("gps"), dict) and (
        memory.metadata["gps"].get("latitude") is not None
    )
    has_camera = isinstance(memory.metadata.get("camera"), dict) and bool(memory.metadata["camera"])

    if has_dt:
        score += 40.0
    if has_gps:
        score += 40.0
    if has_camera:
        score += 20.0

    reasons: list[str] = []
    if has_dt and has_gps:
        reasons.append("Includes capture timestamp and GPS metadata")
    elif has_dt or has_gps:
        reasons.append("Includes travel metadata")

    return min(100.0, round(score, 2)), reasons


def _normalized_weights(
    quality_w: float,
    importance_w: float,
    diversity_w: float,
    metadata_w: float,
) -> tuple[float, float, float, float]:
    total = quality_w + importance_w + diversity_w + metadata_w
    if total <= 0:
        return 0.35, 0.35, 0.20, 0.10
    return (
        quality_w / total,
        importance_w / total,
        diversity_w / total,
        metadata_w / total,
    )


def _compute_diversity_against_selected(
    candidate: RankedPhotoCandidate,
    selected: list[RankedPhotoCandidate],
) -> tuple[float, list[str]]:
    """Compute diversity score (0-100) relative to already-selected photos on the same day."""
    if not selected:
        return 100.0, ["Top representative moment for this day"]

    score = 100.0
    reasons: list[str] = []

    same_category = any(s.category == candidate.category for s in selected)
    if same_category:
        score -= 40.0
    else:
        reasons.append(f"Different activity ({candidate.category})")

    if candidate.location_label != "Location unknown":
        same_location = any(s.location_label == candidate.location_label for s in selected)
        if same_location:
            score -= 35.0
        else:
            reasons.append("Distinct location")

    if candidate.caption_key and any(s.caption_key == candidate.caption_key for s in selected):
        score -= 15.0

    return max(0.0, min(100.0, round(score, 2))), reasons


def rank_trip_highlights(
    trip: TripResponse,
    memories: list[MemoryDocument],
    analyses_by_memory_id: dict[str, ImageAnalysisDocument],
    upload_root: Path,
    count_per_day: int = 3,
    blur_variance_reference: float = 300.0,
    resolution_megapixels_reference: float = 4.0,
    quality_weight: float = 0.35,
    importance_weight: float = 0.35,
    diversity_weight: float = 0.20,
    metadata_weight: float = 0.10,
) -> list[RankedPhotoCandidate]:
    """Rank eligible photos per travel day while avoiding exact duplicates and promoting diversity."""
    w_q, w_i, w_d, w_m = _normalized_weights(
        quality_weight, importance_weight, diversity_weight, metadata_weight
    )

    # Only eligible photos participate (notes and videos are excluded from photo highlights).
    photos = [
        m for m in sorted(memories, key=lambda x: x.id or "")
        if m.memory_type == MemoryType.PHOTO and m.id is not None
    ]
    if not photos:
        return []

    # Reuse Module 4's exact SHA-256 duplicate detection.
    dup_report = detect_exact_duplicates(trip.id, photos, upload_root)
    duplicate_group_by_id: dict[str, str] = {}
    for group in dup_report.exact_duplicate_groups:
        for mem_id in group.memory_ids:
            duplicate_group_by_id[mem_id] = group.group_id

    by_day: dict[int, list[RankedPhotoCandidate]] = defaultdict(list)

    for photo in photos:
        assert photo.id is not None
        eff_date, _, _ = resolve_effective_timestamp(photo)
        # Map to trip day number (1-indexed). Clamp out-of-range dates to nearest boundary day
        # only if within trip, otherwise skip? Wait: Module 4 groups within [start_date, end_date]
        # as Day 1..N; let's compute day_number = (eff_date - trip.start_date).days + 1 for
        # photos within [trip.start_date, trip.end_date].
        if not (trip.start_date <= eff_date <= trip.end_date):
            continue
        day_number = (eff_date - trip.start_date).days + 1

        quality = assess_photo_quality(
            upload_root=upload_root,
            storage_path=photo.storage_path,
            blur_variance_reference=blur_variance_reference,
            resolution_megapixels_reference=resolution_megapixels_reference,
        )
        analysis = analyses_by_memory_id.get(photo.id)
        importance, imp_reasons = score_scene_importance(analysis)
        meta_score, meta_reasons = score_metadata_completeness(photo)
        category = categorize_memory(photo, analysis)

        gps = photo.metadata.get("gps")
        if isinstance(gps, dict) and gps.get("latitude") is not None and gps.get("longitude") is not None:
            loc_label = f"{float(gps['latitude']):.3f},{float(gps['longitude']):.3f}"
        elif analysis and analysis.status == AnalysisStatus.COMPLETED and analysis.result:
            loc_label = str(analysis.result.get("possible_location") or "Location unknown").strip() or "Location unknown"
        else:
            loc_label = "Location unknown"

        caption_key = ""
        if analysis and analysis.status == AnalysisStatus.COMPLETED and analysis.result:
            caption_key = str(analysis.result.get("caption") or "").strip().lower()[:40]

        base_score = w_q * quality.quality_score + w_i * importance + w_m * meta_score + w_d * 100.0
        reasons = list(dict.fromkeys(quality.reasons + imp_reasons + meta_reasons))

        by_day[day_number].append(
            RankedPhotoCandidate(
                memory=photo,
                day_number=day_number,
                travel_date=eff_date,
                category=category,
                location_label=loc_label,
                caption_key=caption_key,
                quality=quality,
                scene_importance_score=importance,
                metadata_score=meta_score,
                diversity_score=100.0,
                final_score=round(base_score, 2),
                reasons=reasons,
            )
        )

    all_ranked: list[RankedPhotoCandidate] = []
    for day_number in sorted(by_day.keys()):
        day_candidates = by_day[day_number]
        # Filter out exact duplicates within the same day/trip by keeping the highest base-score representative.
        best_for_dup_group: dict[str, RankedPhotoCandidate] = {}
        eligible: list[RankedPhotoCandidate] = []
        skipped_duplicates: list[RankedPhotoCandidate] = []

        for cand in sorted(
            day_candidates,
            key=lambda c: (-c.final_score, c.memory.id or ""),
        ):
            if not cand.quality.is_readable:
                skipped_duplicates.append(cand)
                continue
            dup_gid = duplicate_group_by_id.get(cand.memory.id or "")
            if dup_gid is not None:
                if dup_gid in best_for_dup_group:
                    cand.reasons.append("Excluded as exact duplicate of another photo")
                    skipped_duplicates.append(cand)
                    continue
                best_for_dup_group[dup_gid] = cand
            eligible.append(cand)

        selected: list[RankedPhotoCandidate] = []
        remaining = list(eligible)

        while remaining and len(selected) < count_per_day:
            best_cand: RankedPhotoCandidate | None = None
            best_score = -1.0
            best_div_score = 100.0
            best_div_reasons: list[str] = []

            for cand in remaining:
                div_score, div_reasons = _compute_diversity_against_selected(cand, selected)
                total = round(
                    w_q * cand.quality.quality_score
                    + w_i * cand.scene_importance_score
                    + w_d * div_score
                    + w_m * cand.metadata_score,
                    2,
                )
                if total > best_score or (
                    total == best_score
                    and best_cand is not None
                    and (cand.memory.id or "") < (best_cand.memory.id or "")
                ):
                    best_score = total
                    best_cand = cand
                    best_div_score = div_score
                    best_div_reasons = div_reasons

            if best_cand is None:
                break
            best_cand.diversity_score = best_div_score
            best_cand.final_score = max(0.0, min(100.0, best_score))
            best_cand.reasons = list(dict.fromkeys(best_cand.reasons + best_div_reasons))
            best_cand.is_recommended = True
            selected.append(best_cand)
            remaining.remove(best_cand)

        # Update final scores for remaining non-selected candidates against selected set.
        for cand in remaining:
            div_score, _ = _compute_diversity_against_selected(cand, selected)
            cand.diversity_score = div_score
            cand.final_score = max(
                0.0,
                min(
                    100.0,
                    round(
                        w_q * cand.quality.quality_score
                        + w_i * cand.scene_importance_score
                        + w_d * div_score
                        + w_m * cand.metadata_score,
                        2,
                    ),
                ),
            )
            cand.is_recommended = False

        all_ranked.extend(selected)
        all_ranked.extend(remaining)
        all_ranked.extend(skipped_duplicates)

    return all_ranked
