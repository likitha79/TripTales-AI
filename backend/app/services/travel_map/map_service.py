"""Service layer for Interactive Travel Map, GPS validation, and manual locations."""

import math
from datetime import date, datetime, timezone
from typing import Any, Literal

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
from app.models.location import (
    LocationSource,
    MemoryLocationDocument,
    VerificationStatus,
)
from app.models.memory import MemoryDocument, MemoryType
from app.schemas.location import (
    LocationUpsertRequest,
    MapCenter,
    MapMarkerResponse,
    MapNearbyGroupResponse,
    MapTripSummary,
    MapUnlocatedMemoryResponse,
    MemoryLocationResponse,
    TripMapResponse,
)
from app.services.computer_vision.analysis_repository import ImageAnalysisRepository
from app.services.media.memory_repository import MemoryRepository
from app.services.organization.organizer import (
    _haversine_km,
    categorize_memory,
    resolve_effective_timestamp,
)
from app.services.travel_map.location_repository import LocationRepository
from app.services.trips.trip_service import TripService


def _validate_coordinates(
    raw_lat: Any,
    raw_lon: Any,
    raw_alt: Any = None,
) -> tuple[bool, float | None, float | None, float | None]:
    """Validate coordinate ranges without inventing or coercing invalid values."""
    if not isinstance(raw_lat, (int, float)) or not isinstance(raw_lon, (int, float)):
        return False, None, None, None
    lat = float(raw_lat)
    lon = float(raw_lon)
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return False, None, None, None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return False, None, None, None
    alt: float | None = None
    if isinstance(raw_alt, (int, float)) and math.isfinite(float(raw_alt)):
        alt = round(float(raw_alt), 2)
    return True, round(lat, 6), round(lon, 6), alt


def extract_exif_gps_state(
    memory: MemoryDocument,
) -> tuple[
    Literal["valid", "missing", "invalid"],
    float | None,
    float | None,
    float | None,
]:
    """Inspect existing EXIF GPS metadata and distinguish missing vs invalid GPS."""
    gps = memory.metadata.get("gps")
    if gps is None:
        return "missing", None, None, None
    if not isinstance(gps, dict):
        return "invalid", None, None, None
    raw_lat = gps.get("latitude")
    raw_lon = gps.get("longitude")
    if raw_lat is None and raw_lon is None:
        return "missing", None, None, None
    is_valid, lat, lon, alt = _validate_coordinates(raw_lat, raw_lon, gps.get("altitude"))
    if not is_valid:
        return "invalid", None, None, None
    return "valid", lat, lon, alt


def _build_thumbnail_url(trip_id: str, memory: MemoryDocument) -> str | None:
    """Return a safe relative API media URL without exposing filesystem paths."""
    if memory.id is None:
        return None
    if memory.memory_type == MemoryType.PHOTO and memory.storage_path:
        return f"/api/trips/{trip_id}/memories/{memory.id}/media"
    if memory.memory_type == MemoryType.VIDEO:
        frames = memory.metadata.get("frames")
        if isinstance(frames, list) and frames:
            return f"/api/trips/{trip_id}/memories/{memory.id}/media"
    return None


class TravelMapService:
    """Coordinates GPS extraction, manual location overrides, nearby grouping, and map payloads."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        trip_service: TripService,
        settings: Settings,
        embedding_service: Any | None = None,
    ) -> None:
        self.database = database
        self.trip_service = trip_service
        self.settings = settings
        self.embedding_service = embedding_service

    def _get_repositories(
        self,
    ) -> tuple[MemoryRepository, ImageAnalysisRepository, LocationRepository]:
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return (
            MemoryRepository(self.database),
            ImageAnalysisRepository(self.database),
            LocationRepository(self.database),
        )

    def _get_owned_memory(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> tuple[MemoryDocument, MemoryRepository, LocationRepository]:
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        memory_repo, _, location_repo = self._get_repositories()
        memory = memory_repo.find_by_id(memory_id)
        if memory is None or memory.trip_id != trip_id or memory.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found for this trip.",
            )
        return memory, memory_repo, location_repo

    def _resolve_effective_location(
        self,
        memory: MemoryDocument,
        manual_override: MemoryLocationDocument | None,
        analysis: ImageAnalysisDocument | None,
    ) -> MemoryLocationResponse:
        """Resolve effective location: manual override -> verified EXIF GPS -> AI suggestion -> unknown."""
        assert memory.id is not None
        gps_status, exif_lat, exif_lon, exif_alt = extract_exif_gps_state(memory)

        if manual_override is not None:
            return MemoryLocationResponse(
                id=manual_override.id,
                memory_id=memory.id,
                trip_id=memory.trip_id,
                user_id=memory.user_id,
                latitude=manual_override.latitude,
                longitude=manual_override.longitude,
                altitude=manual_override.altitude,
                location_name=manual_override.location_name,
                location_source=manual_override.location_source,
                verification_status=manual_override.verification_status,
                gps_status=gps_status,
                created_at=manual_override.created_at,
                updated_at=manual_override.updated_at,
            )

        if gps_status == "valid" and exif_lat is not None and exif_lon is not None:
            ai_name: str | None = None
            if (
                analysis is not None
                and analysis.status == AnalysisStatus.COMPLETED
                and analysis.result
            ):
                possible = analysis.result.get("possible_location")
                if isinstance(possible, str) and possible.strip():
                    ai_name = possible.strip()
            return MemoryLocationResponse(
                id=None,
                memory_id=memory.id,
                trip_id=memory.trip_id,
                user_id=memory.user_id,
                latitude=exif_lat,
                longitude=exif_lon,
                altitude=exif_alt,
                location_name=ai_name,
                location_source=LocationSource.EXIF_GPS,
                verification_status=VerificationStatus.VERIFIED,
                gps_status="valid",
                created_at=memory.created_at,
                updated_at=memory.updated_at,
            )

        if (
            analysis is not None
            and analysis.status == AnalysisStatus.COMPLETED
            and analysis.result
        ):
            possible = analysis.result.get("possible_location")
            if isinstance(possible, str) and possible.strip():
                return MemoryLocationResponse(
                    id=None,
                    memory_id=memory.id,
                    trip_id=memory.trip_id,
                    user_id=memory.user_id,
                    latitude=None,
                    longitude=None,
                    altitude=None,
                    location_name=possible.strip(),
                    location_source=LocationSource.AI_SUGGESTION,
                    verification_status=VerificationStatus.UNVERIFIED,
                    gps_status=gps_status,
                    created_at=memory.created_at,
                    updated_at=memory.updated_at,
                )

        return MemoryLocationResponse(
            id=None,
            memory_id=memory.id,
            trip_id=memory.trip_id,
            user_id=memory.user_id,
            latitude=None,
            longitude=None,
            altitude=None,
            location_name=None,
            location_source=None,
            verification_status=VerificationStatus.UNVERIFIED,
            gps_status=gps_status,
            created_at=memory.created_at,
            updated_at=memory.updated_at,
        )

    def upsert_manual_location(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
        payload: LocationUpsertRequest,
    ) -> MemoryLocationResponse:
        """Add or update a manual location for a memory without silently overwriting EXIF GPS."""
        memory, _, location_repo = self._get_owned_memory(trip_id, memory_id, user_id)
        gps_status, _, _, _ = extract_exif_gps_state(memory)

        if gps_status == "valid" and not payload.replace_verified_gps:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Memory already has verified EXIF GPS coordinates. "
                    "Set replace_verified_gps=true to explicitly override."
                ),
            )

        now = datetime.now(timezone.utc)
        verification = (
            VerificationStatus.USER_CONFIRMED
            if payload.confirm
            else VerificationStatus.UNVERIFIED
        )
        doc = MemoryLocationDocument(
            memory_id=memory_id,
            trip_id=trip_id,
            user_id=user_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            altitude=payload.altitude,
            location_name=payload.location_name,
            location_source=LocationSource.MANUAL,
            verification_status=verification,
            created_at=now,
            updated_at=now,
        )
        stored = location_repo.upsert_location(doc)
        if self.embedding_service is not None:
            self.embedding_service.sync_single_memory_safely(trip_id, memory_id, user_id)
        return MemoryLocationResponse(
            id=stored.id,
            memory_id=stored.memory_id,
            trip_id=stored.trip_id,
            user_id=stored.user_id,
            latitude=stored.latitude,
            longitude=stored.longitude,
            altitude=stored.altitude,
            location_name=stored.location_name,
            location_source=stored.location_source,
            verification_status=stored.verification_status,
            gps_status=gps_status,
            created_at=stored.created_at,
            updated_at=stored.updated_at,
        )

    def delete_manual_location(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> None:
        """Remove a manual location override without deleting media or EXIF metadata."""
        _, _, location_repo = self._get_owned_memory(trip_id, memory_id, user_id)
        deleted = location_repo.delete_by_memory_id(trip_id, memory_id, user_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No manual location override found for this memory.",
            )
        if self.embedding_service is not None:
            self.embedding_service.sync_single_memory_safely(trip_id, memory_id, user_id)

    def list_trip_locations(
        self,
        trip_id: str,
        user_id: str,
    ) -> list[MemoryLocationResponse]:
        """List effective location records for all memories in an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        memory_repo, analysis_repo, location_repo = self._get_repositories()
        memories = memory_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        overrides = {loc.memory_id: loc for loc in location_repo.list_by_trip(trip_id, user_id)}

        results: list[MemoryLocationResponse] = []
        for memory in sorted(memories, key=lambda m: m.id or ""):
            if memory.id is None:
                continue
            results.append(
                self._resolve_effective_location(
                    memory=memory,
                    manual_override=overrides.get(memory.id),
                    analysis=analyses.get(memory.id),
                )
            )
        return results

    def get_trip_map(
        self,
        trip_id: str,
        user_id: str,
        start_date: date | None = None,
        end_date: date | None = None,
        activity: str | None = None,
        location_source: LocationSource | None = None,
    ) -> TripMapResponse:
        """Build interactive travel map markers, nearby groups, and unlocated memories."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        memory_repo, analysis_repo, location_repo = self._get_repositories()

        memories = memory_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        overrides = {loc.memory_id: loc for loc in location_repo.list_by_trip(trip_id, user_id)}

        markers: list[MapMarkerResponse] = []
        unlocated: list[MapUnlocatedMemoryResponse] = []

        activity_filter = activity.strip().lower() if activity and activity.strip() else None

        for memory in sorted(memories, key=lambda m: m.id or ""):
            if memory.id is None:
                continue
            capture_date, _, _ = resolve_effective_timestamp(memory)
            if start_date is not None and capture_date < start_date:
                continue
            if end_date is not None and capture_date > end_date:
                continue

            analysis = analyses.get(memory.id)
            category = categorize_memory(memory, analysis)
            if activity_filter and category.lower() != activity_filter:
                continue

            effective_loc = self._resolve_effective_location(
                memory=memory,
                manual_override=overrides.get(memory.id),
                analysis=analysis,
            )
            if location_source is not None and effective_loc.location_source != location_source:
                continue

            caption: str | None = None
            scene_description: str | None = None
            if analysis and analysis.status == AnalysisStatus.COMPLETED and analysis.result:
                caption = analysis.result.get("caption")
                scene_description = analysis.result.get("scene_description")

            thumbnail_url = _build_thumbnail_url(trip_id, memory)

            if (
                effective_loc.latitude is not None
                and effective_loc.longitude is not None
                and effective_loc.location_source is not None
            ):
                markers.append(
                    MapMarkerResponse(
                        memory_id=memory.id,
                        memory_type=memory.memory_type,
                        latitude=effective_loc.latitude,
                        longitude=effective_loc.longitude,
                        altitude=effective_loc.altitude,
                        location_name=effective_loc.location_name,
                        location_source=effective_loc.location_source,
                        verification_status=effective_loc.verification_status,
                        thumbnail_url=thumbnail_url,
                        capture_date=capture_date,
                        caption=caption,
                        scene_description=scene_description,
                        activity_category=category,
                        original_filename=memory.original_filename,
                        title=memory.title,
                    )
                )
            else:
                gps_state: Literal["missing", "invalid"] = (
                    "invalid" if effective_loc.gps_status == "invalid" else "missing"
                )
                unlocated.append(
                    MapUnlocatedMemoryResponse(
                        memory_id=memory.id,
                        memory_type=memory.memory_type,
                        location_name=effective_loc.location_name,
                        location_source=effective_loc.location_source,
                        verification_status=effective_loc.verification_status,
                        gps_status=gps_state,
                        thumbnail_url=thumbnail_url,
                        capture_date=capture_date,
                        caption=caption,
                        scene_description=scene_description,
                        activity_category=category,
                        original_filename=memory.original_filename,
                        title=memory.title,
                    )
                )

        # Group nearby markers via Haversine distance while keeping original marker coordinates unchanged.
        clusters: list[dict[str, Any]] = []
        threshold_km = self.settings.map_location_threshold_km
        for marker in markers:
            matched: dict[str, Any] | None = None
            for cluster in clusters:
                if (
                    _haversine_km(
                        marker.latitude, marker.longitude, cluster["lat"], cluster["lon"]
                    )
                    <= threshold_km
                ):
                    matched = cluster
                    break
            if matched is None:
                matched = {"lat": marker.latitude, "lon": marker.longitude, "markers": []}
                clusters.append(matched)
            matched["markers"].append(marker)
            n = len(matched["markers"])
            matched["lat"] = round(sum(m.latitude for m in matched["markers"]) / n, 6)
            matched["lon"] = round(sum(m.longitude for m in matched["markers"]) / n, 6)

        nearby_groups = [
            MapNearbyGroupResponse(
                group_id=f"nearby-{idx}",
                center_latitude=cluster["lat"],
                center_longitude=cluster["lon"],
                memory_count=len(cluster["markers"]),
                memory_ids=[m.memory_id for m in cluster["markers"]],
                markers=cluster["markers"],
            )
            for idx, cluster in enumerate(clusters, start=1)
        ]

        center: MapCenter | None = None
        if markers:
            center = MapCenter(
                latitude=round(sum(m.latitude for m in markers) / len(markers), 6),
                longitude=round(sum(m.longitude for m in markers) / len(markers), 6),
            )

        return TripMapResponse(
            trip=MapTripSummary(
                id=trip.id,
                title=trip.title,
                destination=trip.destination,
                start_date=trip.start_date,
                end_date=trip.end_date,
            ),
            center=center,
            markers=markers,
            nearby_groups=nearby_groups,
            unlocated_memories=unlocated,
            total_markers=len(markers),
            total_unlocated=len(unlocated),
        )
