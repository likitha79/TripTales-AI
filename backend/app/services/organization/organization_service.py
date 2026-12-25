"""Service layer for Intelligent Travel Memory Organization."""

from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.highlight import HighlightDocument, UserSelectionStatus
from app.models.image_analysis import AnalysisStatus
from app.models.memory import MemoryType
from app.models.organization import TripOrganizationDocument
from app.schemas.organization import (
    AlbumResponse,
    DuplicateReportResponse,
    PersistedDaySummary,
    PosterConfig,
    PresentationMediaItem,
    PresentationSlideItem,
    PresentationUpdateRequest,
    TimelineDayGroup,
    TravelPresentationResponse,
    TripOrganizationResponse,
)
from app.services.computer_vision.analysis_repository import ImageAnalysisRepository
from app.services.journal.pdf_generator import render_presentation_pdf
from app.services.media.memory_repository import MemoryRepository
from app.services.media.storage import resolve_safe_path
from app.services.organization.organization_repository import OrganizationRepository
from app.services.organization.organizer import organize_trip_memories, resolve_effective_timestamp
from app.services.smart_highlights.highlight_repository import HighlightRepository
from app.services.travel_map.location_repository import LocationRepository
from app.services.trips.trip_service import TripService


def _to_organization_response(doc: TripOrganizationDocument) -> TripOrganizationResponse:
    """Convert a stored TripOrganizationDocument into a public API response."""
    if doc.id is None:
        raise ValueError("Organization document is missing an ID.")
    return TripOrganizationResponse(
        id=doc.id,
        trip_id=doc.trip_id,
        user_id=doc.user_id,
        memory_count=doc.memory_count,
        timeline=[TimelineDayGroup.model_validate(item) for item in doc.timeline],
        location_groups=doc.location_groups,
        category_groups=doc.category_groups,
        albums=[AlbumResponse.model_validate(item) for item in doc.albums],
        duplicates=DuplicateReportResponse.model_validate(doc.duplicates),
        daily_summaries=[PersistedDaySummary.model_validate(item) for item in doc.daily_summaries],
        generated_at=doc.generated_at,
        updated_at=doc.updated_at,
    )


class OrganizationService:
    """Coordinates trip ownership, memory/analysis loading, organization, and persistence."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        trip_service: TripService,
        settings: Settings,
    ) -> None:
        self.database = database
        self.trip_service = trip_service
        self.settings = settings

    def _get_repositories(
        self,
    ) -> tuple[MemoryRepository, ImageAnalysisRepository, OrganizationRepository]:
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return (
            MemoryRepository(self.database),
            ImageAnalysisRepository(self.database),
            OrganizationRepository(self.database),
        )

    def organize_trip(self, trip_id: str, user_id: str) -> TripOrganizationResponse:
        """Organize (or idempotently reorganize) all memories for an owned trip."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        memory_repo, analysis_repo, org_repo = self._get_repositories()

        memories = memory_repo.list_by_trip(trip_id, user_id)
        analyses = analysis_repo.list_by_trip(trip_id, user_id)
        analyses_by_memory_id = {a.memory_id: a for a in analyses}

        computed = organize_trip_memories(
            trip=trip,
            memories=memories,
            analyses_by_memory_id=analyses_by_memory_id,
            upload_root=self.settings.upload_root_path,
            location_threshold_km=self.settings.organization_location_threshold_km,
            min_album_size=self.settings.organization_min_album_size,
        )

        existing_org = org_repo.find_by_trip_id(trip_id, user_id)
        existing_summaries = list(existing_org.daily_summaries) if existing_org else []
        existing_creative_kit = existing_org.creative_kit if existing_org else None
        existing_presentation = existing_org.presentation if existing_org else None

        now = datetime.now(timezone.utc)
        org_doc = TripOrganizationDocument(
            trip_id=trip_id,
            user_id=user_id,
            memory_count=computed["memory_count"],
            timeline=computed["timeline"],
            location_groups=computed["location_groups"],
            category_groups=computed["category_groups"],
            albums=computed["albums"],
            duplicates=computed["duplicates"],
            daily_summaries=existing_summaries,
            creative_kit=existing_creative_kit,
            presentation=existing_presentation,
            generated_at=now,
            updated_at=now,
        )
        stored = org_repo.upsert_for_trip(org_doc)
        return _to_organization_response(stored)

    def get_organization(self, trip_id: str, user_id: str) -> TripOrganizationResponse:
        """Retrieve the stored organization for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        _, _, org_repo = self._get_repositories()
        stored = org_repo.find_by_trip_id(trip_id, user_id)
        if stored is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Trip memories have not been organized yet.",
            )
        return _to_organization_response(stored)

    def get_timeline(self, trip_id: str, user_id: str) -> list[TimelineDayGroup]:
        """Retrieve the day-wise chronological timeline for an owned trip."""
        return self.get_organization(trip_id, user_id).timeline

    def get_albums(self, trip_id: str, user_id: str) -> list[AlbumResponse]:
        """Retrieve all generated albums for an owned trip."""
        return self.get_organization(trip_id, user_id).albums

    def get_album_by_id(
        self,
        trip_id: str,
        album_id: str,
        user_id: str,
    ) -> AlbumResponse:
        """Retrieve a single generated album by ID for an owned trip."""
        albums = self.get_albums(trip_id, user_id)
        for album in albums:
            if album.album_id == album_id:
                return album
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Album not found.",
        )

    def get_duplicates(self, trip_id: str, user_id: str) -> DuplicateReportResponse:
        """Retrieve exact duplicate groups and visual similarity status for an owned trip."""
        return self.get_organization(trip_id, user_id).duplicates

    def _build_presentation(
        self,
        trip_id: str,
        user_id: str,
    ) -> tuple[TravelPresentationResponse, dict[str, Path]]:
        """Assemble chronological presentation slides from real MongoDB trip & memory records."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        mem_repo, analysis_repo, org_repo = self._get_repositories()
        assert self.database is not None
        hl_repo = HighlightRepository(self.database)
        loc_repo = LocationRepository(self.database)

        memories = mem_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        highlights = {h.memory_id: h for h in hl_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}
        org_doc = org_repo.find_by_trip_id(trip_id, user_id)

        saved_pres = dict(org_doc.presentation) if (org_doc and org_doc.presentation) else {}
        summaries_by_date: dict[str, str] = {}
        if org_doc and org_doc.daily_summaries:
            for s in org_doc.daily_summaries:
                if isinstance(s, dict) and s.get("travel_date") and s.get("summary"):
                    summaries_by_date[str(s["travel_date"])] = str(s["summary"])

        default_quote = None
        if org_doc and org_doc.creative_kit:
            quotes = org_doc.creative_kit.get("quotes") or []
            if quotes and isinstance(quotes[0], dict):
                default_quote = quotes[0].get("text")

        closing_quote = saved_pres.get("closing_quote") or default_quote
        theme = saved_pres.get("theme") or "classic"

        media_by_date: dict[date, list[PresentationMediaItem]] = defaultdict(list)
        locs_by_date: dict[date, list[str]] = defaultdict(list)
        accepted_highlights: list[PresentationMediaItem] = []
        photo_paths: dict[str, Path] = {}
        first_photo_id: str | None = None

        for mem in memories:
            if mem.id is None or mem.memory_type == MemoryType.NOTE:
                continue
            if mem.memory_type == MemoryType.PHOTO and mem.storage_path:
                if first_photo_id is None:
                    first_photo_id = mem.id
                parts = [p for p in Path(mem.storage_path).parts if p not in ("", ".")]
                if parts:
                    try:
                        photo_paths[mem.id] = resolve_safe_path(self.settings.upload_root_path, *parts)
                    except HTTPException:
                        pass
            elif mem.memory_type == MemoryType.VIDEO:
                frames = mem.metadata.get("frames")
                if isinstance(frames, list) and frames and isinstance(frames[0], dict):
                    rel = frames[0].get("storage_path")
                    if isinstance(rel, str):
                        parts = [p for p in Path(rel).parts if p not in ("", ".")]
                        if parts:
                            try:
                                photo_paths[mem.id] = resolve_safe_path(
                                    self.settings.upload_root_path, *parts
                                )
                            except HTTPException:
                                pass

            eff_date, _, _ = resolve_effective_timestamp(mem)
            an = analyses.get(mem.id)
            ai_desc = (
                an.result.get("caption")
                if an and an.status == AnalysisStatus.COMPLETED and an.result
                else None
            )
            loc = locations.get(mem.id)
            loc_name = loc.location_name if loc and loc.location_name else None
            if loc_name and loc_name not in locs_by_date[eff_date]:
                locs_by_date[eff_date].append(loc_name)

            hl: HighlightDocument | None = highlights.get(mem.id)
            is_hl = bool(hl and hl.user_selection_status == UserSelectionStatus.ACCEPTED)

            item = PresentationMediaItem(
                memory_id=mem.id,
                memory_type=mem.memory_type.value,
                filename=mem.original_filename or mem.title,
                thumbnail_url=f"/api/trips/{trip_id}/memories/{mem.id}/media",
                caption=mem.caption or mem.note_text,
                ai_description=ai_desc,
                location_name=loc_name,
                is_highlight=is_hl,
            )
            media_by_date[eff_date].append(item)
            if is_hl:
                accepted_highlights.append(item)

        saved_poster = saved_pres.get("poster") or {}
        poster = PosterConfig(
            title=saved_poster.get("title") or trip.title,
            subtitle=saved_poster.get("subtitle") or trip.destination,
            travel_dates=saved_poster.get("travel_dates")
            or f"{trip.start_date.isoformat()} to {trip.end_date.isoformat()}",
            style=saved_poster.get("style") or "classic_frame",
            photo_memory_id=saved_poster.get("photo_memory_id") or first_photo_id,
        )

        slides: list[PresentationSlideItem] = [
            PresentationSlideItem(
                slide_id="slide-title",
                slide_type="title",
                title=trip.title,
                subtitle=f"{trip.destination} • {trip.start_date.isoformat()} to {trip.end_date.isoformat()}",
            )
        ]

        for idx, day_dt in enumerate(sorted(media_by_date.keys()), start=1):
            day_iso = day_dt.isoformat()
            slides.append(
                PresentationSlideItem(
                    slide_id=f"slide-day-{idx}",
                    slide_type="day",
                    title=f"Day {idx} — {day_iso}",
                    day_number=idx,
                    travel_date=day_dt,
                    summary=summaries_by_date.get(day_iso),
                    locations=locs_by_date.get(day_dt, []),
                    media=media_by_date[day_dt],
                )
            )

        slides.append(
            PresentationSlideItem(
                slide_id="slide-closing",
                slide_type="closing",
                title=f"Memories of {trip.destination}",
                subtitle="Trip Highlights & Closing Reflection",
                highlights=accepted_highlights,
                quotation=closing_quote,
            )
        )

        return (
            TravelPresentationResponse(
                trip_id=trip_id,
                trip_title=trip.title,
                destination=trip.destination,
                start_date=trip.start_date,
                end_date=trip.end_date,
                theme=theme,
                closing_quote=closing_quote,
                poster=poster,
                slides=slides,
            ),
            photo_paths,
        )

    def get_presentation(self, trip_id: str, user_id: str) -> TravelPresentationResponse:
        """Return the chronological travel presentation and poster settings."""
        pres, _ = self._build_presentation(trip_id, user_id)
        return pres

    def update_presentation(
        self,
        trip_id: str,
        user_id: str,
        payload: PresentationUpdateRequest,
    ) -> TravelPresentationResponse:
        """Persist presentation theme, closing quote, and poster customization."""
        self.trip_service.get_trip(trip_id, user_id)
        _, _, org_repo = self._get_repositories()
        existing = org_repo.find_by_trip_id(trip_id, user_id)
        now = datetime.now(timezone.utc)
        pres_data = {
            "theme": payload.theme,
            "closing_quote": payload.closing_quote,
            "poster": payload.poster.model_dump() if payload.poster else {},
        }
        if existing is None:
            existing = TripOrganizationDocument(
                trip_id=trip_id,
                user_id=user_id,
                memory_count=0,
                timeline=[],
                location_groups=[],
                category_groups=[],
                albums=[],
                duplicates={
                    "trip_id": trip_id,
                    "exact_duplicate_groups": [],
                    "total_duplicate_files": 0,
                    "visual_similarity": {
                        "status": "not_configured",
                        "architecture": "HuggingFace Sentence Transformers + FAISS",
                        "note": "Not run yet.",
                        "similar_groups": [],
                    },
                },
                daily_summaries=[],
                presentation=pres_data,
                generated_at=now,
                updated_at=now,
            )
        else:
            existing.presentation = pres_data
            existing.updated_at = now
        org_repo.upsert_for_trip(existing)
        return self.get_presentation(trip_id, user_id)

    def export_presentation_pdf(self, trip_id: str, user_id: str) -> tuple[bytes, str]:
        """Render and return the landscape PDF for the trip's presentation."""
        pres, photo_paths = self._build_presentation(trip_id, user_id)
        pdf_bytes = render_presentation_pdf(pres, photo_paths)
        return pdf_bytes, f"{pres.trip_title.lower().replace(' ', '_')}_presentation.pdf"
