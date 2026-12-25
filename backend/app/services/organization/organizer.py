"""Pure domain logic for chronological, location, activity, duplicate, and album organization."""

import hashlib
import math
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
from app.models.memory import MemoryDocument, MemoryType
from app.schemas.organization import (
    ActivityCategoryGroup,
    AlbumResponse,
    DuplicateGroup,
    DuplicateReportResponse,
    LocationGroup,
    OrganizedMemoryRef,
    TimelineDayGroup,
    VisualSimilarityInfo,
)
from app.schemas.trip import TripResponse
from app.services.media.storage import resolve_safe_path

ACTIVITY_CATEGORIES: tuple[str, ...] = (
    "Nature",
    "Food",
    "Sightseeing",
    "Adventure",
    "Architecture",
    "Beaches",
    "Wildlife",
    "Culture",
    "Shopping",
    "Transportation",
    "Other",
)

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Beaches": (
        "beach",
        "beaches",
        "shore",
        "shoreline",
        "coast",
        "coastal",
        "ocean",
        "sea",
        "surf",
        "surfing",
        "sand",
        "sandy",
        "lagoon",
        "island",
        "bay",
        "waves",
    ),
    "Food": (
        "food",
        "dining",
        "restaurant",
        "cafe",
        "coffee",
        "meal",
        "dinner",
        "lunch",
        "breakfast",
        "brunch",
        "dish",
        "cuisine",
        "street food",
        "dessert",
        "bakery",
        "pizza",
        "sushi",
        "noodle",
        "ramen",
        "wine",
        "drink",
        "eating",
    ),
    "Adventure": (
        "hike",
        "hiking",
        "trek",
        "trekking",
        "climb",
        "climbing",
        "kayak",
        "kayaking",
        "rafting",
        "diving",
        "snorkel",
        "snorkeling",
        "ski",
        "skiing",
        "paragliding",
        "zipline",
        "camping",
        "trail",
        "summit",
        "adventure",
    ),
    "Wildlife": (
        "wildlife",
        "animal",
        "animals",
        "bird",
        "birds",
        "deer",
        "monkey",
        "elephant",
        "whale",
        "dolphin",
        "fish",
        "turtle",
        "butterfly",
        "zoo",
        "safari",
        "aquarium",
    ),
    "Architecture": (
        "architecture",
        "cathedral",
        "church",
        "temple",
        "shrine",
        "mosque",
        "palace",
        "castle",
        "fort",
        "bridge",
        "tower",
        "skyscraper",
        "pagoda",
        "monument",
        "facade",
        "historic building",
        "archway",
    ),
    "Culture": (
        "culture",
        "cultural",
        "museum",
        "gallery",
        "festival",
        "ceremony",
        "tradition",
        "traditional",
        "art",
        "exhibition",
        "heritage",
        "performance",
        "dance",
        "music",
        "lantern",
    ),
    "Sightseeing": (
        "sightseeing",
        "landmark",
        "viewpoint",
        "overlook",
        "scenic",
        "panorama",
        "panoramic",
        "tour",
        "plaza",
        "square",
        "fountain",
        "statue",
        "cityscape",
        "skyline",
        "observation",
    ),
    "Nature": (
        "nature",
        "mountain",
        "mountains",
        "waterfall",
        "forest",
        "woods",
        "valley",
        "canyon",
        "lake",
        "river",
        "sunset",
        "sunrise",
        "garden",
        "park",
        "flower",
        "trees",
        "glacier",
        "volcano",
        "cliff",
        "meadow",
    ),
    "Shopping": (
        "shopping",
        "market",
        "bazaar",
        "mall",
        "boutique",
        "store",
        "shop",
        "souvenir",
        "souvenirs",
        "stall",
    ),
    "Transportation": (
        "train",
        "station",
        "airport",
        "airplane",
        "flight",
        "bus",
        "subway",
        "metro",
        "ferry",
        "boat",
        "taxi",
        "tram",
        "road trip",
        "highway",
        "bicycle",
        "bike",
    ),
}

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
    "hard to tell",
    "generic",
)


def _slugify(value: str) -> str:
    """Create a deterministic URL-safe identifier slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "group"


def _format_day_label(day_number: int | None, target_date: date) -> str:
    """Format a human-readable timeline day label such as 'Day 1 – December 10'."""
    month_day = f"{target_date.strftime('%B')} {target_date.day}"
    if day_number is not None:
        return f"Day {day_number} – {month_day}"
    return f"Outside Trip Dates – {month_day}"


def resolve_effective_timestamp(
    memory: MemoryDocument,
) -> tuple[
    date,
    str,
    Literal["selected_trip_day", "exif", "video_metadata", "upload_created_at"],
]:
    """Resolve effective date/timestamp, honoring explicit trip day while preserving EXIF."""
    if memory.trip_day_date is not None:
        return (
            memory.trip_day_date,
            memory.trip_day_date.isoformat(),
            "selected_trip_day",
        )

    raw_captured = memory.metadata.get("captured_at")
    if isinstance(raw_captured, str) and raw_captured.strip():
        cleaned = raw_captured.strip()
        try:
            parsed_dt = datetime.fromisoformat(cleaned)
            source: Literal["exif", "video_metadata"] = (
                "exif" if memory.memory_type == MemoryType.PHOTO else "video_metadata"
            )
            return parsed_dt.date(), parsed_dt.isoformat(), source
        except ValueError:
            try:
                parsed_date = date.fromisoformat(cleaned[:10])
                source = "exif" if memory.memory_type == MemoryType.PHOTO else "video_metadata"
                return parsed_date, parsed_date.isoformat(), source
            except ValueError:
                pass

    return memory.created_at.date(), memory.created_at.isoformat(), "upload_created_at"


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two GPS points."""
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * earth_radius_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _extract_gps_pair(memory: MemoryDocument) -> tuple[float, float] | None:
    """Extract valid (latitude, longitude) from preserved memory GPS metadata."""
    gps = memory.metadata.get("gps")
    if not isinstance(gps, dict):
        return None
    lat = gps.get("latitude")
    lon = gps.get("longitude")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        if -90.0 <= float(lat) <= 90.0 and -180.0 <= float(lon) <= 180.0:
            return float(lat), float(lon)
    return None


def _is_reliable_ai_location(analysis: ImageAnalysisDocument | None) -> str | None:
    """Return AI `possible_location` only when confidence is high and not uncertain."""
    if analysis is None or analysis.status != AnalysisStatus.COMPLETED or not analysis.result:
        return None
    possible = analysis.result.get("possible_location")
    if not isinstance(possible, str) or not possible.strip():
        return None
    confidence = str(analysis.result.get("confidence", "")).lower()
    if confidence != "high":
        return None
    uncertainty = str(analysis.result.get("uncertainty_notes") or "").lower()
    if any(phrase in uncertainty for phrase in _UNCERTAIN_PHRASES):
        return None
    if any(phrase in possible.lower() for phrase in _UNCERTAIN_PHRASES):
        return None
    return possible.strip()


def categorize_memory(
    memory: MemoryDocument,
    analysis: ImageAnalysisDocument | None,
) -> str:
    """Categorize a memory into one of the predefined travel activity categories."""
    text_parts: list[str] = []

    if memory.memory_type == MemoryType.PHOTO and analysis and analysis.status == AnalysisStatus.COMPLETED and analysis.result:
        res = analysis.result
        for field in ("activities", "natural_elements", "buildings_and_landmarks", "objects_detected"):
            items = res.get(field) or []
            if isinstance(items, list):
                text_parts.extend(str(item) for item in items)
        for field in ("scene_description", "caption"):
            val = res.get(field)
            if isinstance(val, str):
                text_parts.append(val)
    elif memory.memory_type == MemoryType.NOTE:
        if memory.title:
            text_parts.append(memory.title)
        if memory.note_text:
            text_parts.append(memory.note_text)
    elif memory.memory_type == MemoryType.VIDEO:
        if memory.original_filename:
            text_parts.append(memory.original_filename.replace("_", " ").replace("-", " "))
        if memory.title:
            text_parts.append(memory.title)

    combined = " ".join(text_parts).lower()
    if not combined.strip():
        return "Other"

    scores: dict[str, int] = {}
    for category, keywords in _CATEGORY_KEYWORDS.items():
        score = 0
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", combined):
                score += 1
        if score > 0:
            scores[category] = score

    if not scores:
        return "Other"

    # Deterministic tie-breaking by category order in ACTIVITY_CATEGORIES.
    best_category = max(
        scores.keys(),
        key=lambda cat: (scores[cat], -ACTIVITY_CATEGORIES.index(cat)),
    )
    return best_category


def _compute_file_sha256(upload_root: Path, storage_path: str) -> str | None:
    """Compute SHA-256 hex digest of an uploaded media file without modifying it."""
    parts = [part for part in Path(storage_path).parts if part not in ("", ".")]
    if not parts:
        return None
    try:
        resolved = resolve_safe_path(upload_root, *parts)
    except Exception:
        return None
    if not resolved.is_file():
        return None
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def detect_exact_duplicates(
    trip_id: str,
    memories: list[MemoryDocument],
    upload_root: Path,
) -> DuplicateReportResponse:
    """Detect exact duplicate media files via SHA-256 without deleting any files."""
    by_hash: dict[str, list[MemoryDocument]] = defaultdict(list)
    for memory in memories:
        if memory.memory_type not in (MemoryType.PHOTO, MemoryType.VIDEO):
            continue
        if not memory.storage_path or memory.id is None:
            continue
        sha256 = _compute_file_sha256(upload_root, memory.storage_path)
        if sha256:
            by_hash[sha256].append(memory)

    groups: list[DuplicateGroup] = []
    total_duplicate_files = 0
    for sha256 in sorted(by_hash.keys()):
        items = sorted(by_hash[sha256], key=lambda m: m.id or "")
        if len(items) < 2:
            continue
        total_duplicate_files += len(items)
        groups.append(
            DuplicateGroup(
                group_id=f"dup-{sha256[:12]}",
                sha256=sha256,
                file_size_bytes=items[0].file_size_bytes,
                duplicate_count=len(items),
                memory_ids=[m.id for m in items if m.id is not None],
                filenames=[m.original_filename or m.id or "" for m in items],
            )
        )

    return DuplicateReportResponse(
        trip_id=trip_id,
        exact_duplicate_groups=groups,
        total_duplicate_files=total_duplicate_files,
        visual_similarity=VisualSimilarityInfo(
            status="not_configured",
            architecture="HuggingFace Sentence Transformers + FAISS",
            note=(
                "Visual image-embedding similarity is not enabled in this environment yet. "
                "Exact SHA-256 duplicate detection is active, and text captions are not used "
                "as proof that two photographs are visually identical."
            ),
            similar_groups=[],
        ),
    )


def _dedupe_ids(ids: list[str]) -> list[str]:
    """Preserve order while deduplicating memory IDs."""
    return list(dict.fromkeys(ids))


def organize_trip_memories(
    trip: TripResponse,
    memories: list[MemoryDocument],
    analyses_by_memory_id: dict[str, ImageAnalysisDocument],
    upload_root: Path,
    location_threshold_km: float = 1.0,
    min_album_size: int = 2,
) -> dict[str, Any]:
    """Build deterministic timeline, location, category, album, and duplicate structures."""
    sorted_memories = sorted(memories, key=lambda m: m.id or "")

    # Pre-resolve date, category, and reliable location per memory.
    resolved_records: list[dict[str, Any]] = []
    for memory in sorted_memories:
        if memory.id is None:
            continue
        analysis = analyses_by_memory_id.get(memory.id)
        eff_date, eff_ts, ts_source = resolve_effective_timestamp(memory)
        category = categorize_memory(memory, analysis)
        gps_pair = _extract_gps_pair(memory)
        reliable_ai_loc = _is_reliable_ai_location(analysis)
        caption = (
            analysis.result.get("caption")
            if analysis and analysis.status == AnalysisStatus.COMPLETED and analysis.result
            else None
        )
        resolved_records.append(
            {
                "memory": memory,
                "analysis": analysis,
                "effective_date": eff_date,
                "effective_timestamp": eff_ts,
                "timestamp_source": ts_source,
                "category": category,
                "gps_pair": gps_pair,
                "reliable_ai_location": reliable_ai_loc,
                "caption": caption,
            }
        )

    # 1. Location clustering (GPS Haversine clusters -> reliable AI location -> unknown).
    gps_clusters: list[dict[str, Any]] = []
    ai_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unknown_records: list[dict[str, Any]] = []

    for rec in resolved_records:
        gps_pair = rec["gps_pair"]
        if gps_pair is not None:
            lat, lon = gps_pair
            matched_cluster: dict[str, Any] | None = None
            for cluster in gps_clusters:
                if _haversine_km(lat, lon, cluster["lat"], cluster["lon"]) <= location_threshold_km:
                    matched_cluster = cluster
                    break
            if matched_cluster is None:
                matched_cluster = {
                    "lat": lat,
                    "lon": lon,
                    "records": [],
                }
                gps_clusters.append(matched_cluster)
            matched_cluster["records"].append(rec)
            # Recompute cluster centroid.
            count = len(matched_cluster["records"])
            matched_cluster["lat"] = round(
                sum(r["gps_pair"][0] for r in matched_cluster["records"]) / count, 6
            )
            matched_cluster["lon"] = round(
                sum(r["gps_pair"][1] for r in matched_cluster["records"]) / count, 6
            )
        elif rec["reliable_ai_location"] is not None:
            ai_groups[rec["reliable_ai_location"]].append(rec)
        else:
            unknown_records.append(rec)

    def _to_ref(rec: dict[str, Any], location_label: str) -> OrganizedMemoryRef:
        mem: MemoryDocument = rec["memory"]
        return OrganizedMemoryRef(
            memory_id=mem.id or "",
            memory_type=mem.memory_type,
            title=mem.title,
            original_filename=mem.original_filename,
            caption=rec["caption"],
            effective_date=rec["effective_date"],
            effective_timestamp=rec["effective_timestamp"],
            timestamp_source=rec["timestamp_source"],
            category=rec["category"],
            location_label=location_label,
            gps=mem.metadata.get("gps"),
        )

    location_groups: list[LocationGroup] = []
    ref_by_memory_id: dict[str, OrganizedMemoryRef] = {}

    for idx, cluster in enumerate(gps_clusters, start=1):
        ai_names = [
            r["reliable_ai_location"]
            for r in cluster["records"]
            if r["reliable_ai_location"] is not None
        ]
        if ai_names:
            label = f"{ai_names[0]} ({cluster['lat']:.4f}, {cluster['lon']:.4f})"
        else:
            label = f"GPS Area {idx} ({cluster['lat']:.4f}, {cluster['lon']:.4f})"
        refs = [_to_ref(r, label) for r in cluster["records"]]
        for ref in refs:
            ref_by_memory_id[ref.memory_id] = ref
        location_groups.append(
            LocationGroup(
                group_id=f"loc-gps-{idx}",
                label=label,
                source="gps_cluster",
                is_location_known=True,
                centroid_latitude=cluster["lat"],
                centroid_longitude=cluster["lon"],
                memory_count=len(refs),
                memory_ids=_dedupe_ids([ref.memory_id for ref in refs]),
                memories=refs,
            )
        )

    for loc_name in sorted(ai_groups.keys()):
        recs = ai_groups[loc_name]
        refs = [_to_ref(r, loc_name) for r in recs]
        for ref in refs:
            ref_by_memory_id[ref.memory_id] = ref
        location_groups.append(
            LocationGroup(
                group_id=f"loc-ai-{_slugify(loc_name)}",
                label=loc_name,
                source="ai_confirmed",
                is_location_known=True,
                centroid_latitude=None,
                centroid_longitude=None,
                memory_count=len(refs),
                memory_ids=_dedupe_ids([ref.memory_id for ref in refs]),
                memories=refs,
            )
        )

    if unknown_records:
        unknown_label = "Location unknown"
        refs = [_to_ref(r, unknown_label) for r in unknown_records]
        for ref in refs:
            ref_by_memory_id[ref.memory_id] = ref
        location_groups.append(
            LocationGroup(
                group_id="loc-unknown",
                label=unknown_label,
                source="unknown",
                is_location_known=False,
                centroid_latitude=None,
                centroid_longitude=None,
                memory_count=len(refs),
                memory_ids=_dedupe_ids([ref.memory_id for ref in refs]),
                memories=refs,
            )
        )

    # 2. Chronological timeline grouping.
    by_date: dict[date, list[OrganizedMemoryRef]] = defaultdict(list)
    for rec in resolved_records:
        mem_id = rec["memory"].id or ""
        by_date[rec["effective_date"]].append(ref_by_memory_id[mem_id])

    timeline: list[TimelineDayGroup] = []
    for target_date in sorted(by_date.keys()):
        day_refs = sorted(
            by_date[target_date],
            key=lambda r: (r.effective_timestamp, r.memory_id),
        )
        within_trip = trip.start_date <= target_date <= trip.end_date
        day_number = (target_date - trip.start_date).days + 1 if within_trip else None
        timeline.append(
            TimelineDayGroup(
                day_number=day_number,
                date=target_date,
                label=_format_day_label(day_number, target_date),
                is_within_trip_dates=within_trip,
                memory_count=len(day_refs),
                memories=day_refs,
            )
        )

    # 3. Activity categorization summary.
    by_category: dict[str, list[str]] = defaultdict(list)
    for ref in ref_by_memory_id.values():
        by_category[ref.category].append(ref.memory_id)

    category_groups: list[ActivityCategoryGroup] = []
    for category in ACTIVITY_CATEGORIES:
        ids = _dedupe_ids(sorted(by_category.get(category, [])))
        if ids:
            category_groups.append(
                ActivityCategoryGroup(
                    category=category,
                    memory_count=len(ids),
                    memory_ids=ids,
                )
            )

    # 4. Automatic album generation (day, category, location — avoiding tiny fragmented albums).
    albums: list[AlbumResponse] = []

    for day_group in timeline:
        if day_group.day_number is None:
            continue
        ids = _dedupe_ids([ref.memory_id for ref in day_group.memories])
        albums.append(
            AlbumResponse(
                album_id=f"day-{day_group.day_number}",
                title=f"Day {day_group.day_number} Memories",
                album_type="day",
                description=f"Memories captured on {day_group.label}.",
                memory_count=len(ids),
                memory_ids=ids,
            )
        )

    category_album_bundles: list[tuple[str, str, tuple[str, ...], str]] = [
        ("beaches", "Beach Memories", ("Beaches",), "Coastal and beach moments from your trip."),
        ("food", "Food and Dining", ("Food",), "Restaurants, cafes, and culinary highlights."),
        (
            "nature-adventure",
            "Nature and Adventure",
            ("Nature", "Adventure", "Wildlife"),
            "Outdoor landscapes, trails, and wildlife experiences.",
        ),
        (
            "historical-cultural",
            "Historical Places",
            ("Architecture", "Culture", "Sightseeing"),
            "Landmarks, architecture, and cultural sites.",
        ),
        ("shopping", "Shopping", ("Shopping",), "Markets, shops, and local finds."),
        ("transportation", "On the Move", ("Transportation",), "Transit and travel moments."),
    ]
    for slug, title, cats, desc in category_album_bundles:
        combined_ids: list[str] = []
        for cat in cats:
            combined_ids.extend(sorted(by_category.get(cat, [])))
        unique_ids = _dedupe_ids(combined_ids)
        if len(unique_ids) >= min_album_size:
            albums.append(
                AlbumResponse(
                    album_id=f"category-{slug}",
                    title=title,
                    album_type="category",
                    description=desc,
                    memory_count=len(unique_ids),
                    memory_ids=unique_ids,
                )
            )

    for loc_group in location_groups:
        if not loc_group.is_location_known:
            continue
        if loc_group.memory_count >= min_album_size:
            albums.append(
                AlbumResponse(
                    album_id=f"location-{loc_group.group_id}",
                    title=f"{loc_group.label} Memories",
                    album_type="location",
                    description=f"Memories grouped around {loc_group.label}.",
                    memory_count=loc_group.memory_count,
                    memory_ids=list(loc_group.memory_ids),
                )
            )

    # 5. Exact duplicate detection.
    duplicates = detect_exact_duplicates(trip.id, sorted_memories, upload_root)

    return {
        "memory_count": len(resolved_records),
        "timeline": [group.model_dump(mode="json") for group in timeline],
        "location_groups": [group.model_dump(mode="json") for group in location_groups],
        "category_groups": [group.model_dump(mode="json") for group in category_groups],
        "albums": [album.model_dump(mode="json") for album in albums],
        "duplicates": duplicates.model_dump(mode="json"),
    }
