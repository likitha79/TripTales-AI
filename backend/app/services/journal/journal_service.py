"""Service layer for Module 8: Digital Travel Journal and PDF Export."""

import re
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.highlight import UserSelectionStatus
from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
from app.models.journal import JournalStatus, TravelJournalDocument
from app.models.location import MemoryLocationDocument
from app.models.memory import MemoryDocument, MemoryType
from app.models.story import TravelStoryDocument
from app.schemas.journal import (
    JournalChapterItem,
    JournalCreateRequest,
    JournalPhotoAddRequest,
    JournalPhotoItem,
    JournalUpdateRequest,
    TravelJournalResponse,
)
from app.services.computer_vision.analysis_repository import ImageAnalysisRepository
from app.services.journal.journal_repository import JournalRepository
from app.services.journal.pdf_generator import render_journal_pdf
from app.services.media.memory_repository import MemoryRepository
from app.services.media.storage import resolve_safe_path
from app.services.organization.organizer import resolve_effective_timestamp
from app.services.smart_highlights.highlight_repository import HighlightRepository
from app.services.storytelling.story_repository import StoryRepository
from app.services.travel_map.location_repository import LocationRepository
from app.services.travel_map.map_service import extract_exif_gps_state
from app.services.trips.trip_service import TripService


def _is_meaningful_note(text: str | None) -> bool:
    """Filter out empty, punctuation-only, or obvious random-character test strings."""
    if not text:
        return False
    cleaned = text.strip()
    if len(cleaned) < 4:
        return False
    alnum_chars = [ch for ch in cleaned if ch.isalnum()]
    if len(alnum_chars) < 3:
        return False
    words = [w for w in re.split(r"\s+", cleaned) if any(c.isalnum() for c in w)]
    if len(words) == 1 and len(words[0]) >= 10 and not any(v in words[0].lower() for v in "aeiou"):
        return False
    if len(words) == 1 and re.fullmatch(r"[^a-zA-Z0-9]*[a-z]{8,}", cleaned):
        vowels = sum(1 for c in cleaned.lower() if c in "aeiou")
        if vowels == 0 or vowels / max(len(alnum_chars), 1) < 0.15:
            return False
    return True


def _resolve_trip_day_date(
    memory: MemoryDocument,
    start_date: date,
    end_date: date,
) -> date:
    """Determine the trip date for a memory, preferring verified trip_day_date within trip bounds."""
    if memory.trip_day_date is not None and start_date <= memory.trip_day_date <= end_date:
        return memory.trip_day_date
    cap_date, _, _ = resolve_effective_timestamp(memory)
    return cap_date


def _safe_media_url(trip_id: str, memory_id: str | None) -> str | None:
    if not memory_id:
        return None
    return f"/api/trips/{trip_id}/memories/{memory_id}/media"


def _to_journal_response(doc: TravelJournalDocument) -> TravelJournalResponse:
    """Map a TravelJournalDocument to a public TravelJournalResponse."""
    if doc.id is None:
        raise ValueError("TravelJournal document is missing an ID.")
    chapters = [JournalChapterItem.model_validate(ch) for ch in doc.chapters]
    total_photos = sum(len(ch.photos) for ch in chapters)
    return TravelJournalResponse(
        id=doc.id,
        user_id=doc.user_id,
        trip_id=doc.trip_id,
        trip_title=doc.trip_title,
        destination=doc.destination,
        start_date=doc.start_date,
        end_date=doc.end_date,
        cover_title=doc.cover_title,
        cover_subtitle=doc.cover_subtitle,
        cover_layout=doc.cover_layout,
        introduction=doc.introduction,
        theme=doc.theme,
        cover_photo_memory_id=doc.cover_photo_memory_id,
        cover_photo_url=_safe_media_url(doc.trip_id, doc.cover_photo_memory_id),
        story_id=doc.story_id,
        narrative_text=doc.narrative_text,
        chapters=chapters,
        total_chapters=len(chapters),
        total_photos=total_photos,
        status=doc.status,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _safe_pdf_filename(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", title.strip()).strip("_").lower()
    return f"{slug or 'travel_journal'}.pdf"


class JournalService:
    """Coordinates journal creation, customization, preview, and ReportLab PDF export."""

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
    ) -> tuple[
        MemoryRepository,
        ImageAnalysisRepository,
        HighlightRepository,
        LocationRepository,
        StoryRepository,
        JournalRepository,
    ]:
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return (
            MemoryRepository(self.database),
            ImageAnalysisRepository(self.database),
            HighlightRepository(self.database),
            LocationRepository(self.database),
            StoryRepository(self.database),
            JournalRepository(self.database),
        )

    def _resolve_photo_caption(
        self,
        memory: MemoryDocument,
        analysis: ImageAnalysisDocument | None,
    ) -> str | None:
        if memory.caption and memory.caption.strip():
            return memory.caption.strip()
        if analysis is not None and analysis.status == AnalysisStatus.COMPLETED and analysis.result:
            caption = analysis.result.get("caption")
            if isinstance(caption, str) and caption.strip():
                return caption.strip()
        if memory.title and memory.title.strip():
            return memory.title.strip()
        return None

    def _resolve_location_label(
        self,
        memory: MemoryDocument,
        manual_loc: MemoryLocationDocument | None,
    ) -> str | None:
        if manual_loc is not None and manual_loc.location_name:
            return manual_loc.location_name
        if (
            manual_loc is not None
            and manual_loc.latitude is not None
            and manual_loc.longitude is not None
        ):
            return f"{manual_loc.latitude:.4f}, {manual_loc.longitude:.4f}"
        gps_status, lat, lon, _ = extract_exif_gps_state(memory)
        if gps_status == "valid" and lat is not None and lon is not None:
            return f"{lat:.4f}, {lon:.4f}"
        return None

    def _validate_owned_photo(
        self,
        memory_id: str,
        memories_by_id: dict[str, MemoryDocument],
    ) -> MemoryDocument:
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid memory ID format: {memory_id}",
            )
        memory = memories_by_id.get(memory_id)
        if memory is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Memory not found for this trip: {memory_id}",
            )
        if memory.memory_type != MemoryType.PHOTO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only photo memories can be added to a journal: {memory_id}",
            )
        return memory

    def create_journal(
        self,
        trip_id: str,
        user_id: str,
        payload: JournalCreateRequest,
    ) -> TravelJournalResponse:
        """Create a customizable digital travel journal from stored trip, memory, and story data."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        (
            mem_repo,
            analysis_repo,
            hl_repo,
            loc_repo,
            story_repo,
            journal_repo,
        ) = self._get_repositories()

        memories = mem_repo.list_by_trip(trip_id, user_id)
        memories_by_id = {m.id: m for m in memories if m.id is not None}
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        highlights = {h.memory_id: h for h in hl_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}

        # Resolve optional story (explicit story_id -> selected final -> latest generated)
        chosen_story: TravelStoryDocument | None = None
        if payload.story_id is not None:
            if not ObjectId.is_valid(payload.story_id):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid story ID format.",
                )
            chosen_story = story_repo.find_by_id(trip_id, payload.story_id, user_id)
            if chosen_story is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Story not found for this trip.",
                )
        else:
            selected_stories = story_repo.list_by_trip(trip_id, user_id, selected_only=True)
            if selected_stories:
                chosen_story = selected_stories[0]
            else:
                all_stories = story_repo.list_by_trip(trip_id, user_id)
                if all_stories:
                    chosen_story = all_stories[0]

        # Select photos: explicit list -> accepted highlights -> all non-rejected photos
        selected_photos: list[MemoryDocument] = []
        if payload.photo_memory_ids is not None:
            for mid in payload.photo_memory_ids:
                selected_photos.append(self._validate_owned_photo(mid, memories_by_id))
        else:
            non_rejected_photos = [
                m
                for m in memories
                if m.id is not None
                and m.memory_type == MemoryType.PHOTO
                and not (
                    m.id in highlights
                    and highlights[m.id].user_selection_status == UserSelectionStatus.REJECTED
                )
            ]
            accepted_photos = [
                m
                for m in non_rejected_photos
                if m.id in highlights
                and highlights[m.id].user_selection_status == UserSelectionStatus.ACCEPTED
            ]
            selected_photos = accepted_photos if accepted_photos else non_rejected_photos

        # Cover photo validation / default (chronological first photo)
        selected_photos.sort(
            key=lambda m: (
                resolve_effective_timestamp(m)[0],
                resolve_effective_timestamp(m)[1],
                m.id or "",
            )
        )
        cover_photo_id: str | None = payload.cover_photo_memory_id
        if cover_photo_id is not None:
            self._validate_owned_photo(cover_photo_id, memories_by_id)
        elif selected_photos and selected_photos[0].id is not None:
            cover_photo_id = selected_photos[0].id

        # Group photos and notes chronologically by verified trip date
        photos_by_date: dict[date, list[MemoryDocument]] = defaultdict(list)
        for photo in selected_photos:
            if payload.exclude_cover_from_chapters and cover_photo_id and photo.id == cover_photo_id:
                continue
            cap_date = _resolve_trip_day_date(photo, trip.start_date, trip.end_date)
            if trip.start_date <= cap_date <= trip.end_date:
                photos_by_date[cap_date].append(photo)

        notes_by_date: dict[date, list[str]] = defaultdict(list)
        for mem in memories:
            if mem.memory_type == MemoryType.NOTE and _is_meaningful_note(mem.note_text):
                cap_date = _resolve_trip_day_date(mem, trip.start_date, trip.end_date)
                if trip.start_date <= cap_date <= trip.end_date:
                    notes_by_date[cap_date].append((mem.note_text or "").strip())

        story_summaries_by_date: dict[str, str] = {}
        if chosen_story is not None:
            for item in chosen_story.daily_summaries:
                t_date = item.get("travel_date")
                summary = item.get("summary")
                if isinstance(t_date, str) and isinstance(summary, str) and summary.strip():
                    try:
                        parsed = date.fromisoformat(t_date)
                    except ValueError:
                        continue
                    if trip.start_date <= parsed <= trip.end_date:
                        story_summaries_by_date[t_date] = summary.strip()

        all_dates = sorted(
            set(photos_by_date.keys())
            | set(notes_by_date.keys())
            | {date.fromisoformat(d) for d in story_summaries_by_date}
        )

        chapters: list[dict[str, Any]] = []
        for day_date in all_dates:
            day_number = (day_date - trip.start_date).days + 1
            day_photos = photos_by_date.get(day_date, [])
            day_locations: list[str] = []
            photo_items: list[dict[str, Any]] = []

            for photo in sorted(day_photos, key=lambda m: m.id or ""):
                assert photo.id is not None
                loc_label = self._resolve_location_label(photo, locations.get(photo.id))
                if loc_label and loc_label not in day_locations:
                    day_locations.append(loc_label)
                photo_items.append(
                    JournalPhotoItem(
                        memory_id=photo.id,
                        caption=self._resolve_photo_caption(photo, analyses.get(photo.id)),
                        location_name=loc_label,
                        capture_date=day_date,
                        thumbnail_url=_safe_media_url(trip_id, photo.id),
                    ).model_dump(mode="json")
                )

            day_text = story_summaries_by_date.get(day_date.isoformat(), "")
            if not day_text and notes_by_date.get(day_date):
                day_text = "\n\n".join(notes_by_date[day_date])

            chapters.append(
                JournalChapterItem(
                    chapter_id=f"day-{day_number}",
                    day_number=day_number,
                    travel_date=day_date,
                    title=f"Day {day_number} — {day_date.isoformat()}",
                    story_text=day_text,
                    location_names=day_locations,
                    photos=[JournalPhotoItem.model_validate(p) for p in photo_items],
                ).model_dump(mode="json")
            )

        now = datetime.now(timezone.utc)
        journal_doc = TravelJournalDocument(
            user_id=user_id,
            trip_id=trip_id,
            trip_title=trip.title,
            destination=trip.destination,
            start_date=trip.start_date,
            end_date=trip.end_date,
            cover_title=payload.cover_title or trip.title,
            cover_subtitle=payload.cover_subtitle,
            cover_layout=payload.cover_layout,
            introduction=payload.introduction if payload.introduction is not None else trip.description,
            theme=payload.theme,
            cover_photo_memory_id=cover_photo_id,
            story_id=chosen_story.id if chosen_story else None,
            narrative_text=chosen_story.content if chosen_story else None,
            chapters=chapters,
            status=JournalStatus.DRAFT,
            created_at=now,
            updated_at=now,
        )
        stored = journal_repo.insert_journal(journal_doc)
        return _to_journal_response(stored)

    def _get_owned_journal(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
    ) -> tuple[TravelJournalDocument, JournalRepository]:
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(journal_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid journal ID format.",
            )
        _, _, _, _, _, journal_repo = self._get_repositories()
        journal = journal_repo.find_by_id(trip_id, journal_id, user_id)
        if journal is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Journal not found.",
            )
        return journal, journal_repo

    def list_journals(self, trip_id: str, user_id: str) -> list[TravelJournalResponse]:
        """List all digital journals for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        _, _, _, _, _, journal_repo = self._get_repositories()
        return [_to_journal_response(doc) for doc in journal_repo.list_by_trip(trip_id, user_id)]

    def get_journal(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
    ) -> TravelJournalResponse:
        """Retrieve/preview a single digital journal for an owned trip."""
        journal, _ = self._get_owned_journal(trip_id, journal_id, user_id)
        return _to_journal_response(journal)

    def update_journal(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
        payload: JournalUpdateRequest,
    ) -> TravelJournalResponse:
        """Customize journal title, intro, theme, cover photo, chapter order, text, and captions."""
        journal, journal_repo = self._get_owned_journal(trip_id, journal_id, user_id)
        mem_repo, _, _, _, _, _ = self._get_repositories()
        memories_by_id = {
            m.id: m for m in mem_repo.list_by_trip(trip_id, user_id) if m.id is not None
        }

        updates: dict[str, Any] = {}
        if payload.cover_title is not None:
            updates["cover_title"] = payload.cover_title
        if payload.cover_subtitle is not None:
            updates["cover_subtitle"] = payload.cover_subtitle
        if payload.cover_layout is not None:
            updates["cover_layout"] = payload.cover_layout
        if payload.introduction is not None:
            updates["introduction"] = payload.introduction
        if payload.theme is not None:
            updates["theme"] = payload.theme.value
        if payload.narrative_text is not None:
            updates["narrative_text"] = payload.narrative_text
        if payload.status is not None:
            updates["status"] = payload.status.value
        if payload.cover_photo_memory_id is not None:
            self._validate_owned_photo(payload.cover_photo_memory_id, memories_by_id)
            updates["cover_photo_memory_id"] = ObjectId(payload.cover_photo_memory_id)

        chapters = [dict(ch) for ch in journal.chapters]

        if payload.chapters is not None:
            chapters_by_id = {str(ch["chapter_id"]): ch for ch in chapters}
            for ch_update in payload.chapters:
                target = chapters_by_id.get(ch_update.chapter_id)
                if target is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Chapter not found in journal: {ch_update.chapter_id}",
                    )
                if ch_update.title is not None:
                    target["title"] = ch_update.title
                if ch_update.story_text is not None:
                    target["story_text"] = ch_update.story_text
                if ch_update.photos is not None:
                    validated_photos: list[dict[str, Any]] = []
                    for p in ch_update.photos:
                        self._validate_owned_photo(p.memory_id, memories_by_id)
                        p_copy = p.model_copy(
                            update={"thumbnail_url": _safe_media_url(trip_id, p.memory_id)}
                        )
                        validated_photos.append(p_copy.model_dump(mode="json"))
                    target["photos"] = validated_photos

        if payload.chapter_order is not None:
            existing_ids = [str(ch["chapter_id"]) for ch in chapters]
            if set(payload.chapter_order) != set(existing_ids) or len(
                payload.chapter_order
            ) != len(existing_ids):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="chapter_order must contain each existing chapter_id exactly once.",
                )
            chapters_by_id = {str(ch["chapter_id"]): ch for ch in chapters}
            chapters = [chapters_by_id[cid] for cid in payload.chapter_order]

        if payload.chapters is not None or payload.chapter_order is not None:
            updates["chapters"] = chapters

        if not updates:
            return _to_journal_response(journal)

        updated = journal_repo.update_journal(trip_id, journal_id, user_id, updates)
        assert updated is not None
        return _to_journal_response(updated)

    def add_photo(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
        payload: JournalPhotoAddRequest,
    ) -> TravelJournalResponse:
        """Add an owned photo memory to a journal chapter without altering original memories."""
        journal, journal_repo = self._get_owned_journal(trip_id, journal_id, user_id)
        mem_repo, analysis_repo, _, loc_repo, _, _ = self._get_repositories()
        memories_by_id = {
            m.id: m for m in mem_repo.list_by_trip(trip_id, user_id) if m.id is not None
        }
        photo = self._validate_owned_photo(payload.memory_id, memories_by_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}

        cap_date = _resolve_trip_day_date(photo, journal.start_date, journal.end_date)
        day_num = max(1, (cap_date - journal.start_date).days + 1)
        loc_label = self._resolve_location_label(photo, locations.get(photo.id or ""))
        caption = payload.caption or self._resolve_photo_caption(photo, analyses.get(photo.id or ""))

        new_photo = JournalPhotoItem(
            memory_id=payload.memory_id,
            caption=caption,
            location_name=loc_label,
            capture_date=cap_date,
            thumbnail_url=_safe_media_url(trip_id, payload.memory_id),
        ).model_dump(mode="json")

        chapters = [dict(ch) for ch in journal.chapters]
        if not chapters:
            chapters.append(
                JournalChapterItem(
                    chapter_id=f"day-{day_num}",
                    day_number=day_num,
                    travel_date=cap_date,
                    title=f"Day {day_num} — {cap_date.isoformat()}",
                    story_text="",
                    location_names=[loc_label] if loc_label else [],
                    photos=[JournalPhotoItem.model_validate(new_photo)],
                ).model_dump(mode="json")
            )
        else:
            target = None
            if payload.chapter_id is not None:
                target = next(
                    (c for c in chapters if str(c["chapter_id"]) == payload.chapter_id),
                    None,
                )
                if target is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Chapter not found in journal: {payload.chapter_id}",
                    )
            else:
                target = next(
                    (c for c in chapters if c.get("travel_date") == cap_date.isoformat()),
                    chapters[0],
                )
            existing_photos = list(target.get("photos") or [])
            if any(str(p.get("memory_id")) == payload.memory_id for p in existing_photos):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Photo is already present in this chapter.",
                )
            existing_photos.append(new_photo)
            target["photos"] = existing_photos

        updated = journal_repo.update_journal(
            trip_id, journal_id, user_id, {"chapters": chapters}
        )
        assert updated is not None
        return _to_journal_response(updated)

    def remove_photo(
        self,
        trip_id: str,
        journal_id: str,
        memory_id: str,
        user_id: str,
    ) -> TravelJournalResponse:
        """Remove a photo from the journal without deleting the underlying trip memory."""
        journal, journal_repo = self._get_owned_journal(trip_id, journal_id, user_id)
        chapters = [dict(ch) for ch in journal.chapters]
        removed = False
        for ch in chapters:
            orig = list(ch.get("photos") or [])
            filtered = [p for p in orig if str(p.get("memory_id")) != memory_id]
            if len(filtered) != len(orig):
                ch["photos"] = filtered
                removed = True

        updates: dict[str, Any] = {}
        if removed:
            updates["chapters"] = chapters
        if journal.cover_photo_memory_id == memory_id:
            updates["cover_photo_memory_id"] = None
            removed = True

        if not removed:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Photo not found in this journal.",
            )

        updated = journal_repo.update_journal(trip_id, journal_id, user_id, updates)
        assert updated is not None
        return _to_journal_response(updated)

    def export_pdf(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
    ) -> tuple[bytes, str]:
        """Render the digital travel journal as a formatted PDF without exposing disk paths."""
        journal, _ = self._get_owned_journal(trip_id, journal_id, user_id)
        mem_repo, _, _, _, _, _ = self._get_repositories()
        memories_by_id = {
            m.id: m for m in mem_repo.list_by_trip(trip_id, user_id) if m.id is not None
        }

        referenced_ids: set[str] = set()
        if journal.cover_photo_memory_id:
            referenced_ids.add(journal.cover_photo_memory_id)
        for ch in journal.chapters:
            for p in ch.get("photos") or []:
                mid = str(p.get("memory_id") or "")
                if mid:
                    referenced_ids.add(mid)

        photo_paths: dict[str, Path] = {}
        for mid in referenced_ids:
            mem = memories_by_id.get(mid)
            if mem is None or not mem.storage_path:
                continue
            try:
                safe_path = resolve_safe_path(self.settings.upload_root_path, mem.storage_path)
            except HTTPException:
                continue
            if safe_path.exists() and safe_path.is_file():
                photo_paths[mid] = safe_path

        pdf_bytes = render_journal_pdf(journal, photo_paths)
        return pdf_bytes, _safe_pdf_filename(journal.cover_title)

    def delete_journal(
        self,
        trip_id: str,
        journal_id: str,
        user_id: str,
    ) -> None:
        """Delete a digital travel journal without deleting trip memories or stories."""
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(journal_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid journal ID format.",
            )
        _, _, _, _, _, journal_repo = self._get_repositories()
        deleted = journal_repo.delete_by_id(trip_id, journal_id, user_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Journal not found.",
            )
