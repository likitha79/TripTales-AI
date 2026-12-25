"""Service layer for Module 7: Generative AI Travel Storytelling."""

from collections import defaultdict
from datetime import date, datetime, timezone
import logging
import re
from typing import Any
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.highlight import HighlightDocument, UserSelectionStatus
from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
from app.models.location import LocationSource, MemoryLocationDocument
from app.models.memory import MemoryDocument, MemoryType
from app.models.story import StoryStatus, StoryStyle, TravelStoryDocument
from app.models.social_post import SocialPostDocument
from app.schemas.story import (
    CreativeKitGenerateRequest,
    CreativeKitResponse,
    CreativeKitUpdateRequest,
    DailySummariesGenerateRequest,
    DailySummariesResponse,
    DailySummaryItem,
    PhotoCaptionItem,
    PhotoCaptionsRequest,
    PhotoCaptionsResponse,
    PhotoSocialGenerateRequest,
    PhotoSocialGenerateResponse,
    SocialPostItem,
    SocialPostResponse,
    SocialPostSaveRequest,
    SocialPostUpdateRequest,
    StoryEditRequest,
    StoryGenerateRequest,
    StoryRegenerateRequest,
    TravelQuoteItem,
    TravelStoryResponse,
)
from app.schemas.trip import TripResponse
from app.services.computer_vision.analysis_repository import ImageAnalysisRepository
from app.services.media.memory_repository import MemoryRepository
from app.services.organization.organizer import resolve_effective_timestamp
from app.services.smart_highlights.highlight_repository import HighlightRepository
from app.services.storytelling.groq_story_client import (
    GroqStoryClient,
    StoryConfigurationError,
    StoryProviderError,
    StoryRateLimitError,
    StoryTimeoutError,
    validate_story_configuration,
)
from app.services.storytelling.story_repository import StoryRepository
from app.services.travel_map.location_repository import LocationRepository
from app.services.travel_map.map_service import extract_exif_gps_state
from app.services.trips.trip_service import TripService
from app.utils.metrics import record_story_generation, record_story_regeneration
from app.utils.observability import trace_operation

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[A-Za-z]+")
_VOWELS = set("aeiouyAEIOUY")
_CONSONANT_RUN_RE = re.compile(r"[bcdfghjklmnpqrstvwxzBCDFGHJKLMNPQRSTVWXZ]{6,}")
_REPEATED_CHAR_RE = re.compile(r"(.)\1{3,}")
_COMMON_SHORT_WORDS = {
    "a", "an", "am", "at", "be", "by", "do", "go", "he", "hi", "if", "in",
    "is", "it", "me", "my", "no", "of", "on", "or", "so", "to", "up", "us", "we",
}


def is_meaningful_note(text: str | None) -> bool:
    """Return False for blank, punctuation-only, or random keyboard-mash notes.

    Never modifies stored memory records; used strictly to keep summary prompts clean.
    """
    if not text or not isinstance(text, str):
        return False
    cleaned = text.strip()
    if len(cleaned) < 3:
        return False

    # Reject strings with excessive leading/only punctuation or almost no alphabetic content.
    alpha_count = sum(1 for ch in cleaned if ch.isalpha())
    if alpha_count < 2:
        return False
    if alpha_count / max(len(cleaned.replace(" ", "")), 1) < 0.45:
        return False

    words = _WORD_RE.findall(cleaned)
    if not words:
        return False

    # Reject single random-looking gibberish tokens such as ",rlgrgmrgmgmr" or "asdfghjkl".
    meaningful_words = 0
    for word in words:
        lower = word.lower()
        if lower in _COMMON_SHORT_WORDS:
            meaningful_words += 1
            continue
        if len(word) < 2:
            continue
        if _REPEATED_CHAR_RE.search(lower):
            continue
        if _CONSONANT_RUN_RE.search(lower):
            continue
        vowel_count = sum(1 for ch in lower if ch in _VOWELS)
        if vowel_count == 0 and len(lower) >= 3:
            continue
        if len(lower) >= 8 and vowel_count / len(lower) < 0.2:
            continue
        meaningful_words += 1

    return meaningful_words >= 1


def _to_story_response(doc: TravelStoryDocument) -> TravelStoryResponse:
    """Map a TravelStoryDocument to a public TravelStoryResponse."""
    if doc.id is None:
        raise ValueError("TravelStory document is missing an ID.")
    return TravelStoryResponse(
        id=doc.id,
        user_id=doc.user_id,
        trip_id=doc.trip_id,
        story_group_id=doc.story_group_id,
        title=doc.title,
        content=doc.content,
        writing_style=doc.writing_style,
        daily_summaries=[DailySummaryItem.model_validate(d) for d in doc.daily_summaries],
        source_memory_ids=list(doc.source_memory_ids),
        instructions=doc.instructions,
        version=doc.version,
        status=doc.status,
        is_selected=doc.is_selected,
        parent_story_id=doc.parent_story_id,
        model=doc.model,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _translate_groq_error(exc: Exception) -> HTTPException:
    """Convert Groq client errors into safe HTTP responses without leaking secrets."""
    if isinstance(exc, StoryConfigurationError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    if isinstance(exc, StoryRateLimitError):
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        )
    if isinstance(exc, StoryTimeoutError):
        return HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
        )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=str(exc),
    )


class StorytellingService:
    """Coordinates grounded trip context assembly, Groq storytelling, and versioned persistence."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        trip_service: TripService,
        settings: Settings,
        story_client: GroqStoryClient | None = None,
        embedding_service: Any | None = None,
        vision_service: Any | None = None,
    ) -> None:
        self.database = database
        self.trip_service = trip_service
        self.settings = settings
        self.story_client = story_client or GroqStoryClient()
        self.embedding_service = embedding_service
        self.vision_service = vision_service

    async def _ensure_day_photos_analyzed(
        self,
        user_id: str,
        target_memories: list[MemoryDocument],
        analyses: dict[str, ImageAnalysisDocument],
    ) -> bool:
        """Analyze any unanalyzed photo memories for the scoped trip/day using the existing vision service.

        Returns True if at least one new analysis succeeded so the caller can reload analyses.
        Gracefully skips unavailable files, already-completed analyses, or provider errors.
        """
        if self.vision_service is None:
            return False

        analyzed_any = False
        for memory in target_memories:
            if memory.id is None or memory.memory_type != MemoryType.PHOTO:
                continue
            existing = analyses.get(memory.id)
            if existing is not None and existing.status == AnalysisStatus.COMPLETED:
                continue
            try:
                await self.vision_service.analyze_memory(memory.id, user_id)
                analyzed_any = True
            except HTTPException as exc:
                # 409 means another request already completed/started it; reload so we pick it up.
                if exc.status_code == status.HTTP_409_CONFLICT:
                    analyzed_any = True
                else:
                    logger.warning(
                        "Skipping vision analysis for memory %s during daily summary (status=%s).",
                        memory.id,
                        exc.status_code,
                    )
            except Exception as exc:  # noqa: BLE001 - degrade gracefully per photo
                logger.warning(
                    "Skipping vision analysis for memory %s during daily summary (%s).",
                    memory.id,
                    type(exc).__name__,
                )
        return analyzed_any

    def _get_repositories(
        self,
    ) -> tuple[
        MemoryRepository,
        ImageAnalysisRepository,
        HighlightRepository,
        LocationRepository,
        StoryRepository,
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
        )

    def _build_memory_fact(
        self,
        memory: MemoryDocument,
        capture_date: date,
        timestamp_source: str,
        analysis: ImageAnalysisDocument | None,
        highlight: HighlightDocument | None,
        manual_location: MemoryLocationDocument | None,
    ) -> dict[str, Any]:
        """Build a grounded fact dictionary separating verified facts from uncertain/missing data."""
        assert memory.id is not None
        verified_facts: dict[str, Any] = {
            "memory_id": memory.id,
            "memory_type": memory.memory_type.value,
            "capture_date": capture_date.isoformat(),
            "is_accepted_highlight": (
                highlight is not None
                and highlight.user_selection_status == UserSelectionStatus.ACCEPTED
            ),
        }
        uncertain_or_missing: list[str] = []

        if timestamp_source == "upload_fallback":
            uncertain_or_missing.append("capture_timestamp_missing_using_upload_date")

        if memory.title and is_meaningful_note(memory.title):
            verified_facts["title"] = memory.title.strip()
        if memory.caption:
            if is_meaningful_note(memory.caption):
                verified_facts["caption"] = memory.caption.strip()
            else:
                uncertain_or_missing.append("low_quality_caption_ignored")
        if memory.note_text:
            if is_meaningful_note(memory.note_text):
                verified_facts["note_text"] = memory.note_text.strip()
            else:
                uncertain_or_missing.append("low_quality_note_ignored")

        if analysis is not None and analysis.status == AnalysisStatus.COMPLETED and analysis.result:
            res = analysis.result
            verified_facts["vision_analysis"] = {
                "scene_description": res.get("scene_description"),
                "caption": res.get("caption"),
                "objects_detected": res.get("objects_detected", []),
                "buildings_and_landmarks": res.get("buildings_and_landmarks", []),
                "natural_elements": res.get("natural_elements", []),
                "activities": res.get("activities", []),
            }
            possible_loc = res.get("possible_location")
            if isinstance(possible_loc, str) and possible_loc.strip():
                uncertain_or_missing.append(
                    f"ai_suggested_location_unverified: {possible_loc.strip()}"
                )
        else:
            uncertain_or_missing.append("image_analysis_unavailable")

        gps_status, exif_lat, exif_lon, _ = extract_exif_gps_state(memory)
        if manual_location is not None and (
            manual_location.latitude is not None or manual_location.location_name
        ):
            verified_facts["location"] = {
                "source": manual_location.location_source.value,
                "name": manual_location.location_name,
                "latitude": manual_location.latitude,
                "longitude": manual_location.longitude,
            }
        elif gps_status == "valid" and exif_lat is not None and exif_lon is not None:
            verified_facts["location"] = {
                "source": LocationSource.EXIF_GPS.value,
                "latitude": exif_lat,
                "longitude": exif_lon,
            }
        else:
            uncertain_or_missing.append(f"gps_location_{gps_status}")

        return {
            "verified_facts": verified_facts,
            "uncertain_or_missing": uncertain_or_missing,
        }

    def _assemble_trip_context(
        self,
        trip: TripResponse,
        memories: list[MemoryDocument],
        analyses: dict[str, ImageAnalysisDocument],
        highlights: dict[str, HighlightDocument],
        locations: dict[str, MemoryLocationDocument],
        requested_memory_ids: list[str] | None = None,
    ) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
        """Assemble chronological, highlight-aware, grounded context for Groq."""
        requested_set = set(requested_memory_ids) if requested_memory_ids else None
        eligible: list[tuple[date, datetime, MemoryDocument]] = []

        for memory in memories:
            if memory.id is None:
                continue
            if requested_set is not None and memory.id not in requested_set:
                continue
            hl = highlights.get(memory.id)
            if hl is not None and hl.user_selection_status == UserSelectionStatus.REJECTED:
                continue
            capture_date, effective_dt, _ = resolve_effective_timestamp(memory)
            eligible.append((capture_date, effective_dt, memory))

        if not eligible:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No eligible non-rejected memories are available for this trip.",
            )

        eligible.sort(key=lambda item: (item[0], item[1], item[2].id or ""))

        grouped_by_date: dict[date, list[dict[str, Any]]] = defaultdict(list)
        source_memory_ids: list[str] = []

        for capture_date, _, memory in eligible:
            assert memory.id is not None
            _, _, ts_source = resolve_effective_timestamp(memory)
            fact = self._build_memory_fact(
                memory=memory,
                capture_date=capture_date,
                timestamp_source=ts_source,
                analysis=analyses.get(memory.id),
                highlight=highlights.get(memory.id),
                manual_location=locations.get(memory.id),
            )
            grouped_by_date[capture_date].append(fact)
            source_memory_ids.append(memory.id)

        sorted_dates = sorted(grouped_by_date.keys())
        days_context: list[dict[str, Any]] = []
        day_scaffold: list[dict[str, Any]] = []
        for idx, travel_day in enumerate(sorted_dates, start=1):
            day_facts = grouped_by_date[travel_day]
            # Put accepted highlights first within each day while preserving chronological context.
            day_facts_sorted = sorted(
                day_facts,
                key=lambda f: not f["verified_facts"]["is_accepted_highlight"],
            )
            day_mem_ids = [f["verified_facts"]["memory_id"] for f in day_facts]
            days_context.append(
                {
                    "day_number": idx,
                    "travel_date": travel_day.isoformat(),
                    "memories": day_facts_sorted,
                }
            )
            day_scaffold.append(
                {
                    "day_number": idx,
                    "travel_date": travel_day,
                    "source_memory_ids": day_mem_ids,
                }
            )

        context_payload = {
            "trip": {
                "title": trip.title,
                "destination": trip.destination,
                "start_date": trip.start_date.isoformat(),
                "end_date": trip.end_date.isoformat(),
                "description": trip.description,
            },
            "chronological_days": days_context,
        }
        return context_payload, source_memory_ids, day_scaffold

    def _attach_semantic_context(
        self,
        context_payload: dict[str, Any],
        trip: TripResponse,
        user_id: str,
        instructions: str | None,
        allowed_memory_ids: set[str],
    ) -> None:
        """Optionally enrich story context with FAISS semantic matches for this user and trip."""
        if self.embedding_service is None:
            return
        query_parts = [trip.title, trip.destination]
        if trip.description:
            query_parts.append(trip.description)
        if instructions:
            query_parts.append(instructions)
        query_text = " ".join(part.strip() for part in query_parts if part and part.strip())
        if not query_text:
            return

        try:
            search_res = self.embedding_service.search_trip(
                trip_id=trip.id,
                user_id=user_id,
                query=query_text,
                top_k=self.settings.semantic_search_default_top_k,
            )
        except Exception:
            return

        matches = [
            {
                "memory_id": hit.memory_id,
                "score": hit.score,
                "matched_text": hit.matched_text,
            }
            for hit in search_res.results
            if hit.memory_id in allowed_memory_ids
        ]
        if matches:
            context_payload["semantic_retrieval_context"] = matches

    def _normalize_daily_summaries(
        self,
        raw_summaries: list[dict[str, Any]],
        day_scaffold: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Align LLM-returned daily summaries with verified chronological day metadata.

        Matches by `travel_date` first, then integer/string `day_number`, and for single-day
        requests aligns a single valid returned item to that requested day.
        """
        scaffold_by_day = {d["day_number"]: d for d in day_scaffold}
        scaffold_by_date = {
            (d["travel_date"].isoformat() if isinstance(d["travel_date"], date) else str(d["travel_date"])[:10]): d
            for d in day_scaffold
        }
        normalized: list[dict[str, Any]] = []
        seen_days: set[int] = set()

        for item in raw_summaries:
            if not isinstance(item, dict):
                continue
            summary_text = item.get("summary")
            if not isinstance(summary_text, str) or not summary_text.strip():
                continue

            scaffold = None
            raw_date = item.get("travel_date")
            if isinstance(raw_date, str) and raw_date.strip():
                scaffold = scaffold_by_date.get(raw_date.strip()[:10])

            if scaffold is None:
                raw_day = item.get("day_number")
                parsed_day: int | None = None
                if isinstance(raw_day, int) and not isinstance(raw_day, bool):
                    parsed_day = raw_day
                elif isinstance(raw_day, str) and raw_day.strip().isdigit():
                    parsed_day = int(raw_day.strip())
                if parsed_day is not None:
                    scaffold = scaffold_by_day.get(parsed_day)

            if scaffold is None and len(day_scaffold) == 1 and len(raw_summaries) == 1:
                scaffold = day_scaffold[0]

            if scaffold is None:
                continue

            day_num = scaffold["day_number"]
            if day_num in seen_days:
                continue
            seen_days.add(day_num)
            travel_dt = scaffold["travel_date"]
            normalized.append(
                {
                    "day_number": day_num,
                    "travel_date": travel_dt.isoformat() if isinstance(travel_dt, date) else str(travel_dt)[:10],
                    "summary": summary_text.strip(),
                    "source_memory_ids": scaffold["source_memory_ids"],
                }
            )

        normalized.sort(key=lambda x: x["day_number"])
        return normalized

    async def generate_story(
        self,
        trip_id: str,
        user_id: str,
        payload: StoryGenerateRequest,
    ) -> TravelStoryResponse:
        """Generate and persist a new grounded travel story for an owned trip."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        try:
            _, model = validate_story_configuration(self.settings)
        except StoryConfigurationError as exc:
            raise _translate_groq_error(exc) from exc

        mem_repo, analysis_repo, hl_repo, loc_repo, story_repo = self._get_repositories()
        memories = mem_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        highlights = {h.memory_id: h for h in hl_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}

        context_payload, source_memory_ids, day_scaffold = self._assemble_trip_context(
            trip=trip,
            memories=memories,
            analyses=analyses,
            highlights=highlights,
            locations=locations,
            requested_memory_ids=payload.memory_ids,
        )
        with trace_operation(
            "story.generate",
            trace_name="story.generate",
            user_id=user_id,
            input_data={
                "trip_id": trip_id,
                "writing_style": payload.writing_style.value,
                "include_daily_summaries": payload.include_daily_summaries,
                "memory_count": len(source_memory_ids),
            },
            metadata={
                "trip_id": trip_id,
                "model": model,
                "writing_style": payload.writing_style.value,
            },
        ) as obs:
            self._attach_semantic_context(
                context_payload=context_payload,
                trip=trip,
                user_id=user_id,
                instructions=payload.instructions,
                allowed_memory_ids=set(source_memory_ids),
            )

            try:
                generated = await self.story_client.generate_story(
                    context_payload=context_payload,
                    writing_style=payload.writing_style,
                    instructions=payload.instructions,
                    include_daily_summaries=payload.include_daily_summaries,
                    settings=self.settings,
                )
            except (
                StoryConfigurationError,
                StoryRateLimitError,
                StoryTimeoutError,
                StoryProviderError,
            ) as exc:
                record_story_generation("generate", "error", error_type=type(exc).__name__)
                obs.record_error(exc)
                raise _translate_groq_error(exc) from exc

            daily_summaries = (
                self._normalize_daily_summaries(generated["daily_summaries"], day_scaffold)
                if payload.include_daily_summaries
                else []
            )

            now = datetime.now(timezone.utc)
            story_doc = TravelStoryDocument(
                user_id=user_id,
                trip_id=trip_id,
                story_group_id=uuid4().hex,
                title=generated["title"],
                content=generated["content"],
                writing_style=payload.writing_style,
                model=model,
                version=1,
                status=StoryStatus.GENERATED,
                is_selected=False,
                source_memory_ids=source_memory_ids,
                daily_summaries=daily_summaries,
                instructions=payload.instructions,
                parent_story_id=None,
                created_at=now,
                updated_at=now,
            )
            stored = story_repo.insert_story(story_doc)
            record_story_generation("generate", "success")
            obs.update(
                output={
                    "story_id": stored.id,
                    "version": stored.version,
                    "title": stored.title,
                },
            )
            return _to_story_response(stored)

    def list_stories(
        self,
        trip_id: str,
        user_id: str,
        story_group_id: str | None = None,
        selected_only: bool = False,
    ) -> list[TravelStoryResponse]:
        """List all story versions for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        _, _, _, _, story_repo = self._get_repositories()
        docs = story_repo.list_by_trip(
            trip_id=trip_id,
            user_id=user_id,
            story_group_id=story_group_id,
            selected_only=selected_only,
        )
        return [_to_story_response(doc) for doc in docs]

    def get_story(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
    ) -> TravelStoryResponse:
        """Retrieve a specific story version for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(story_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid story ID format.",
            )
        _, _, _, _, story_repo = self._get_repositories()
        doc = story_repo.find_by_id(trip_id, story_id, user_id)
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Story not found.",
            )
        return _to_story_response(doc)

    async def regenerate_story(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
        payload: StoryRegenerateRequest,
    ) -> TravelStoryResponse:
        """Regenerate a story with a new style/instruction while preserving the original version."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(story_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid story ID format.",
            )
        try:
            _, model = validate_story_configuration(self.settings)
        except StoryConfigurationError as exc:
            raise _translate_groq_error(exc) from exc

        mem_repo, analysis_repo, hl_repo, loc_repo, story_repo = self._get_repositories()
        existing = story_repo.find_by_id(trip_id, story_id, user_id)
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Story not found.",
            )

        style = payload.writing_style or existing.writing_style
        memories = mem_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        highlights = {h.memory_id: h for h in hl_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}

        context_payload, source_memory_ids, day_scaffold = self._assemble_trip_context(
            trip=trip,
            memories=memories,
            analyses=analyses,
            highlights=highlights,
            locations=locations,
            requested_memory_ids=existing.source_memory_ids or None,
        )
        with trace_operation(
            "story.regenerate",
            trace_name="story.regenerate",
            user_id=user_id,
            input_data={
                "trip_id": trip_id,
                "parent_story_id": story_id,
                "story_group_id": existing.story_group_id,
                "writing_style": style.value,
                "include_daily_summaries": payload.include_daily_summaries,
            },
            metadata={
                "trip_id": trip_id,
                "parent_story_id": story_id,
                "story_group_id": existing.story_group_id,
                "model": model,
                "writing_style": style.value,
            },
        ) as obs:
            self._attach_semantic_context(
                context_payload=context_payload,
                trip=trip,
                user_id=user_id,
                instructions=payload.instructions,
                allowed_memory_ids=set(source_memory_ids),
            )

            try:
                generated = await self.story_client.generate_story(
                    context_payload=context_payload,
                    writing_style=style,
                    instructions=payload.instructions,
                    include_daily_summaries=payload.include_daily_summaries,
                    settings=self.settings,
                )
            except (
                StoryConfigurationError,
                StoryRateLimitError,
                StoryTimeoutError,
                StoryProviderError,
            ) as exc:
                record_story_regeneration("error")
                obs.record_error(exc)
                raise _translate_groq_error(exc) from exc

            daily_summaries = (
                self._normalize_daily_summaries(generated["daily_summaries"], day_scaffold)
                if payload.include_daily_summaries
                else []
            )

            next_version = story_repo.get_next_version(trip_id, user_id, existing.story_group_id)
            now = datetime.now(timezone.utc)
            new_doc = TravelStoryDocument(
                user_id=user_id,
                trip_id=trip_id,
                story_group_id=existing.story_group_id,
                title=generated["title"],
                content=generated["content"],
                writing_style=style,
                model=model,
                version=next_version,
                status=StoryStatus.GENERATED,
                is_selected=False,
                source_memory_ids=source_memory_ids,
                daily_summaries=daily_summaries,
                instructions=payload.instructions,
                parent_story_id=existing.id,
                created_at=now,
                updated_at=now,
            )
            stored = story_repo.insert_story(new_doc)
            record_story_regeneration("success")
            obs.update(
                output={
                    "story_id": stored.id,
                    "version": stored.version,
                    "parent_story_id": existing.id,
                },
            )
            return _to_story_response(stored)

    def edit_story(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
        payload: StoryEditRequest,
    ) -> TravelStoryResponse:
        """Create a revised story version from user edits while preserving the original."""
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(story_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid story ID format.",
            )
        if payload.title is None and payload.content is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one of title or content to edit.",
            )

        _, _, _, _, story_repo = self._get_repositories()
        existing = story_repo.find_by_id(trip_id, story_id, user_id)
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Story not found.",
            )

        next_version = story_repo.get_next_version(trip_id, user_id, existing.story_group_id)
        now = datetime.now(timezone.utc)
        revised_doc = TravelStoryDocument(
            user_id=user_id,
            trip_id=trip_id,
            story_group_id=existing.story_group_id,
            title=payload.title or existing.title,
            content=payload.content or existing.content,
            writing_style=existing.writing_style,
            model=existing.model,
            version=next_version,
            status=StoryStatus.FINAL if payload.mark_selected else StoryStatus.REVISED,
            is_selected=False,
            source_memory_ids=list(existing.source_memory_ids),
            daily_summaries=list(existing.daily_summaries),
            instructions=payload.instructions,
            parent_story_id=existing.id,
            created_at=now,
            updated_at=now,
        )
        stored = story_repo.insert_story(revised_doc)
        if payload.mark_selected and stored.id is not None:
            selected = story_repo.select_version(
                trip_id=trip_id,
                story_id=stored.id,
                user_id=user_id,
                story_group_id=stored.story_group_id,
            )
            if selected is not None:
                stored = selected
        return _to_story_response(stored)

    def select_story_version(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
    ) -> TravelStoryResponse:
        """Mark a specific story version as the selected/final version."""
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(story_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid story ID format.",
            )
        _, _, _, _, story_repo = self._get_repositories()
        existing = story_repo.find_by_id(trip_id, story_id, user_id)
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Story not found.",
            )
        selected = story_repo.select_version(
            trip_id=trip_id,
            story_id=story_id,
            user_id=user_id,
            story_group_id=existing.story_group_id,
        )
        assert selected is not None
        return _to_story_response(selected)

    def delete_story(
        self,
        trip_id: str,
        story_id: str,
        user_id: str,
    ) -> None:
        """Delete a story version for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(story_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid story ID format.",
            )
        _, _, _, _, story_repo = self._get_repositories()
        deleted = story_repo.delete_by_id(trip_id, story_id, user_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Story not found.",
            )

    async def generate_daily_summaries(
        self,
        trip_id: str,
        user_id: str,
        payload: DailySummariesGenerateRequest,
    ) -> DailySummariesResponse:
        """Generate chronological daily travel summaries for an owned trip and persist them."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        try:
            _, model = validate_story_configuration(self.settings)
        except StoryConfigurationError as exc:
            raise _translate_groq_error(exc) from exc

        mem_repo, analysis_repo, hl_repo, loc_repo, _ = self._get_repositories()
        memories = mem_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        highlights = {h.memory_id: h for h in hl_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}

        # Pre-check which memories belong to the requested trip/day so we analyze actual
        # uploaded photographs strictly for the target day(s) before generating summaries.
        if self.vision_service is not None:
            initial_context, _, initial_scaffold = self._assemble_trip_context(
                trip=trip,
                memories=memories,
                analyses=analyses,
                highlights=highlights,
                locations=locations,
            )
            if payload.travel_date is not None:
                scoped_scaffold = [
                    d for d in initial_scaffold if d["travel_date"] == payload.travel_date
                ]
            elif payload.day_number is not None:
                scoped_scaffold = [
                    d for d in initial_scaffold if d["day_number"] == payload.day_number
                ]
            else:
                scoped_scaffold = initial_scaffold

            scoped_ids = {
                mid
                for day_entry in scoped_scaffold
                for mid in day_entry.get("source_memory_ids", [])
            }
            scoped_memories = [m for m in memories if m.id in scoped_ids]
            if await self._ensure_day_photos_analyzed(user_id, scoped_memories, analyses):
                analyses = {
                    a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)
                }

        context_payload, _, day_scaffold = self._assemble_trip_context(
            trip=trip,
            memories=memories,
            analyses=analyses,
            highlights=highlights,
            locations=locations,
        )

        # If a specific travel_date or day_number was requested, scope context and scaffold
        if payload.travel_date is not None:
            target_iso = payload.travel_date.isoformat()
            target_scaffold = [d for d in day_scaffold if d["travel_date"] == payload.travel_date]
            if not target_scaffold:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"No memories found for {target_iso} to summarize.",
                )
            day_scaffold = target_scaffold
            context_payload = {
                **context_payload,
                "chronological_days": [
                    d
                    for d in context_payload.get("chronological_days", [])
                    if d.get("travel_date") == target_iso
                ],
            }
        elif payload.day_number is not None:
            target_scaffold = [d for d in day_scaffold if d["day_number"] == payload.day_number]
            if not target_scaffold:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Day {payload.day_number} has no memories to summarize.",
                )
            day_scaffold = target_scaffold
            context_payload = {
                **context_payload,
                "chronological_days": [
                    d
                    for d in context_payload.get("chronological_days", [])
                    if d.get("day_number") == payload.day_number
                ],
            }

        # Track days with insufficient descriptive data (no caption, note, analysis, or location)
        insufficient_days: set[int] = set()
        for day_ctx in context_payload.get("chronological_days", []):
            has_rich_detail = any(
                bool(
                    m.get("verified_facts", {}).get("caption")
                    or m.get("verified_facts", {}).get("note_text")
                    or m.get("verified_facts", {}).get("vision_analysis")
                    or m.get("verified_facts", {}).get("location")
                )
                for m in day_ctx.get("memories", [])
            )
            if not has_rich_detail:
                insufficient_days.add(int(day_ctx["day_number"]))

        # Gather any existing persisted summaries for the target day(s) so regeneration
        # produces genuinely fresh wording rather than repeating the old text.
        previous_summaries: dict[str, str] = {}
        existing_org = None
        if self.database is not None:
            from app.services.organization.organization_repository import (
                OrganizationRepository,
            )

            try:
                org_repo = OrganizationRepository(self.database)
                existing_org = org_repo.find_by_trip_id(trip_id, user_id)
            except KeyError:
                existing_org = None
            if existing_org is not None:
                target_dates = {
                    (d["travel_date"].isoformat() if isinstance(d["travel_date"], date) else str(d["travel_date"])[:10])
                    for d in day_scaffold
                }
                for existing_s in existing_org.daily_summaries:
                    if not isinstance(existing_s, dict):
                        continue
                    s_date = str(existing_s.get("travel_date") or "")[:10]
                    s_text = existing_s.get("summary")
                    if s_date in target_dates and isinstance(s_text, str) and s_text.strip():
                        previous_summaries[s_date] = s_text.strip()

        with trace_operation(
            "story.daily_summaries",
            trace_name="story.daily_summaries",
            user_id=user_id,
            input_data={
                "trip_id": trip_id,
                "writing_style": payload.writing_style.value,
                "day_count": len(day_scaffold),
                "is_regeneration": bool(previous_summaries),
            },
            metadata={
                "trip_id": trip_id,
                "model": model,
                "writing_style": payload.writing_style.value,
            },
        ) as obs:
            scoped_day_memories = [
                m["verified_facts"]
                for d in context_payload.get("chronological_days", [])
                for m in d.get("memories", [])
            ]
            logger.info(
                "daily_summaries.start trip_id=%s day_number=%s travel_date=%s "
                "memory_count=%d memory_ids=%s has_previous=%s model=%s",
                trip_id,
                payload.day_number,
                payload.travel_date.isoformat() if payload.travel_date else None,
                len(scoped_day_memories),
                [m.get("memory_id") for m in scoped_day_memories],
                bool(previous_summaries),
                model,
            )
            try:
                raw_summaries = await self.story_client.generate_daily_summaries(
                    context_payload=context_payload,
                    writing_style=payload.writing_style,
                    instructions=payload.instructions,
                    settings=self.settings,
                    **({"previous_summaries": previous_summaries} if previous_summaries else {}),
                )
            except (
                StoryConfigurationError,
                StoryRateLimitError,
                StoryTimeoutError,
                StoryProviderError,
            ) as exc:
                record_story_generation("daily_summaries", "error", error_type=type(exc).__name__)
                obs.record_error(exc)
                raise _translate_groq_error(exc) from exc

            logger.info(
                "daily_summaries.groq_response trip_id=%s raw_count=%d",
                trip_id,
                len(raw_summaries),
            )

            normalized = self._normalize_daily_summaries(raw_summaries, day_scaffold)
            if not normalized:
                err = StoryProviderError(
                    "AI did not return a valid summary for the requested day. Please retry."
                )
                record_story_generation("daily_summaries", "error", error_type="empty_normalized")
                obs.record_error(err)
                raise _translate_groq_error(err)

            now = datetime.now(timezone.utc)
            enriched: list[dict[str, Any]] = []
            for item in normalized:
                day_num = int(item["day_number"])
                travel_dt = item["travel_date"]
                travel_iso = travel_dt.isoformat() if isinstance(travel_dt, date) else str(travel_dt)
                enriched.append(
                    {
                        "day_number": day_num,
                        "travel_date": travel_iso,
                        "summary": item["summary"],
                        "source_memory_ids": list(item.get("source_memory_ids") or []),
                        "insufficient_data": day_num in insufficient_days,
                        "is_stale": False,
                        "model": model,
                        "writing_style": payload.writing_style.value,
                        "updated_at": now,
                    }
                )

            # Persist generated summaries onto trip_organizations (merging if single day)
            db_updated = False
            db_doc_id = None
            if self.database is not None and existing_org is not None:
                from app.services.organization.organization_repository import (
                    OrganizationRepository,
                )

                org_repo = OrganizationRepository(self.database)
                by_date: dict[str, dict[str, Any]] = {
                    str(s["travel_date"]): dict(s)
                    for s in existing_org.daily_summaries
                    if isinstance(s, dict) and s.get("travel_date") is not None
                }
                for entry in enriched:
                    by_date[str(entry["travel_date"])] = entry
                merged = [by_date[k] for k in sorted(by_date.keys())]
                existing_org.daily_summaries = merged
                existing_org.updated_at = now
                saved_org = org_repo.upsert_for_trip(existing_org)
                db_updated = True
                db_doc_id = saved_org.id

            logger.info(
                "daily_summaries.persisted trip_id=%s db_updated=%s org_doc_id=%s updated_at=%s returned_dates=%s",
                trip_id,
                db_updated,
                db_doc_id,
                now.isoformat(),
                [e["travel_date"] for e in enriched],
            )

            record_story_generation("daily_summaries", "success")
            obs.update(output={"summary_count": len(enriched)})
            return DailySummariesResponse(
                trip_id=trip_id,
                writing_style=payload.writing_style,
                model=model,
                daily_summaries=[DailySummaryItem.model_validate(d) for d in enriched],
            )

    async def generate_photo_captions(
        self,
        trip_id: str,
        user_id: str,
        payload: PhotoCaptionsRequest,
    ) -> PhotoCaptionsResponse:
        """Generate grounded captions for selected photos reusing stored image analysis."""
        self.trip_service.get_trip(trip_id, user_id)
        try:
            _, model = validate_story_configuration(self.settings)
        except StoryConfigurationError as exc:
            raise _translate_groq_error(exc) from exc

        mem_repo, analysis_repo, hl_repo, loc_repo, _ = self._get_repositories()
        memories_by_id = {
            m.id: m for m in mem_repo.list_by_trip(trip_id, user_id) if m.id is not None
        }
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        highlights = {h.memory_id: h for h in hl_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}

        photo_contexts: list[dict[str, Any]] = []
        analysis_presence: dict[str, bool] = {}

        for mid in payload.memory_ids:
            if not ObjectId.is_valid(mid):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid memory ID format: {mid}",
                )
            memory = memories_by_id.get(mid)
            if memory is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Memory not found for this trip: {mid}",
                )
            if memory.memory_type != MemoryType.PHOTO:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Captions are only supported for photo memories: {mid}",
                )
            hl = highlights.get(mid)
            if hl is not None and hl.user_selection_status == UserSelectionStatus.REJECTED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Rejected photo memory cannot be captioned: {mid}",
                )

            capture_date, _, ts_source = resolve_effective_timestamp(memory)
            analysis = analyses.get(mid)
            has_analysis = bool(
                analysis is not None
                and analysis.status == AnalysisStatus.COMPLETED
                and analysis.result
            )
            analysis_presence[mid] = has_analysis
            photo_contexts.append(
                self._build_memory_fact(
                    memory=memory,
                    capture_date=capture_date,
                    timestamp_source=ts_source,
                    analysis=analysis,
                    highlight=hl,
                    manual_location=locations.get(mid),
                )
            )

        with trace_operation(
            "story.photo_captions",
            trace_name="story.photo_captions",
            user_id=user_id,
            input_data={
                "trip_id": trip_id,
                "photo_count": len(payload.memory_ids),
                "writing_style": payload.writing_style.value,
            },
            metadata={
                "trip_id": trip_id,
                "model": model,
                "writing_style": payload.writing_style.value,
            },
        ) as obs:
            try:
                raw_captions = await self.story_client.generate_photo_captions(
                    photo_contexts=photo_contexts,
                    writing_style=payload.writing_style,
                    instructions=payload.instructions,
                    settings=self.settings,
                )
            except (
                StoryConfigurationError,
                StoryRateLimitError,
                StoryTimeoutError,
                StoryProviderError,
            ) as exc:
                record_story_generation("photo_captions", "error", error_type=type(exc).__name__)
                obs.record_error(exc)
                raise _translate_groq_error(exc) from exc

            caption_map: dict[str, str] = {}
            for item in raw_captions:
                if not isinstance(item, dict):
                    continue
                mid = item.get("memory_id")
                text = item.get("caption")
                if isinstance(mid, str) and isinstance(text, str) and text.strip():
                    caption_map[mid] = text.strip()

            results: list[PhotoCaptionItem] = []
            for mid in payload.memory_ids:
                caption_text = caption_map.get(mid)
                if not caption_text:
                    record_story_generation("photo_captions", "error", error_type="incomplete_response")
                    err_http = HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail="Groq photo captions response omitted one or more requested photos.",
                    )
                    obs.record_error(err_http)
                    raise err_http
                results.append(
                    PhotoCaptionItem(
                        memory_id=mid,
                        caption=caption_text,
                        based_on_analysis=analysis_presence[mid],
                    )
                )

            record_story_generation("photo_captions", "success")
            obs.update(output={"caption_count": len(results)})
            return PhotoCaptionsResponse(
                trip_id=trip_id,
                writing_style=payload.writing_style,
                model=model,
                captions=results,
            )

    def _upsert_creative_kit(
        self,
        trip_id: str,
        user_id: str,
        kit_data: dict[str, Any],
    ) -> None:
        """Persist creative kit onto `trip_organizations` without creating a separate collection."""
        if self.database is None:
            return
        from app.models.organization import TripOrganizationDocument
        from app.services.organization.organization_repository import OrganizationRepository

        try:
            org_repo = OrganizationRepository(self.database)
            existing = org_repo.find_by_trip_id(trip_id, user_id)
        except KeyError:
            return

        now = datetime.now(timezone.utc)
        if existing is None:
            existing = TripOrganizationDocument(
                trip_id=trip_id,
                user_id=user_id,
                memory_count=0,
                timeline=[],
                location_groups=[],
                category_groups=[],
                albums=[],
                duplicates={"trip_id": trip_id, "exact_duplicate_groups": [], "total_duplicate_files": 0, "visual_similarity": {"status": "not_configured", "architecture": "HuggingFace Sentence Transformers + FAISS", "note": "Not run yet.", "similar_groups": []}},
                daily_summaries=[],
                creative_kit=kit_data,
                generated_at=now,
                updated_at=now,
            )
        else:
            existing.creative_kit = kit_data
            existing.updated_at = now
        org_repo.upsert_for_trip(existing)

    def get_creative_kit(self, trip_id: str, user_id: str) -> CreativeKitResponse:
        """Retrieve persisted social media posts, creative titles, and quotes for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        if self.database is None:
            return CreativeKitResponse(trip_id=trip_id)
        from app.services.organization.organization_repository import OrganizationRepository

        try:
            org_repo = OrganizationRepository(self.database)
            existing = org_repo.find_by_trip_id(trip_id, user_id)
        except KeyError:
            existing = None

        if existing is None or not existing.creative_kit:
            return CreativeKitResponse(trip_id=trip_id)
        return CreativeKitResponse.model_validate({"trip_id": trip_id, **existing.creative_kit})

    def update_creative_kit(
        self,
        trip_id: str,
        user_id: str,
        payload: CreativeKitUpdateRequest,
    ) -> CreativeKitResponse:
        """Save user edits to social posts, creative titles, quotes, and closing messages."""
        self.trip_service.get_trip(trip_id, user_id)
        current = self.get_creative_kit(trip_id, user_id)
        now = datetime.now(timezone.utc)
        kit_data = {
            "writing_style": current.writing_style,
            "post_length": current.post_length,
            "model": current.model,
            "creative_titles": [t.strip() for t in payload.creative_titles if t.strip()],
            "instagram_posts": [p.model_dump() for p in payload.instagram_posts],
            "facebook_posts": [p.model_dump() for p in payload.facebook_posts],
            "short_captions": [c.strip() for c in payload.short_captions if c.strip()],
            "hashtags": [h.strip() for h in payload.hashtags if h.strip()],
            "quotes": [q.model_dump() for q in payload.quotes],
            "closing_messages": [m.strip() for m in payload.closing_messages if m.strip()],
            "updated_at": now,
        }
        self._upsert_creative_kit(trip_id, user_id, kit_data)
        return CreativeKitResponse.model_validate({"trip_id": trip_id, **kit_data})

    async def generate_creative_kit(
        self,
        trip_id: str,
        user_id: str,
        payload: CreativeKitGenerateRequest,
    ) -> CreativeKitResponse:
        """Generate grounded social posts, creative titles, quotes, and closing messages via Groq."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        try:
            _, model = validate_story_configuration(self.settings)
        except StoryConfigurationError as exc:
            raise _translate_groq_error(exc) from exc

        mem_repo, analysis_repo, hl_repo, loc_repo, _ = self._get_repositories()
        memories = mem_repo.list_by_trip(trip_id, user_id)
        analyses = {a.memory_id: a for a in analysis_repo.list_by_trip(trip_id, user_id)}
        highlights = {h.memory_id: h for h in hl_repo.list_by_trip(trip_id, user_id)}
        locations = {loc.memory_id: loc for loc in loc_repo.list_by_trip(trip_id, user_id)}

        context_payload, _, _ = self._assemble_trip_context(
            trip=trip,
            memories=memories,
            analyses=analyses,
            highlights=highlights,
            locations=locations,
        )

        with trace_operation(
            "story.creative_kit",
            trace_name="story.creative_kit",
            user_id=user_id,
            input_data={
                "trip_id": trip_id,
                "writing_style": payload.writing_style.value,
                "post_length": payload.post_length,
            },
            metadata={
                "trip_id": trip_id,
                "model": model,
                "writing_style": payload.writing_style.value,
            },
        ) as obs:
            try:
                raw = await self.story_client.generate_creative_kit(
                    context_payload=context_payload,
                    writing_style=payload.writing_style,
                    post_length=payload.post_length,
                    instructions=payload.instructions,
                    settings=self.settings,
                )
            except (
                StoryConfigurationError,
                StoryRateLimitError,
                StoryTimeoutError,
                StoryProviderError,
            ) as exc:
                record_story_generation("creative_kit", "error", error_type=type(exc).__name__)
                obs.record_error(exc)
                raise _translate_groq_error(exc) from exc

            def _str_list(val: Any) -> list[str]:
                if not isinstance(val, list):
                    return []
                return [str(x).strip() for x in val if isinstance(x, str) and x.strip()]

            def _post_list(val: Any) -> list[dict[str, str]]:
                if not isinstance(val, list):
                    return []
                items: list[dict[str, str]] = []
                for x in val:
                    if isinstance(x, dict) and isinstance(x.get("text"), str) and x["text"].strip():
                        items.append(
                            {
                                "tone": str(x.get("tone") or payload.writing_style.value),
                                "text": x["text"].strip(),
                            }
                        )
                return items

            def _quote_list(val: Any) -> list[dict[str, str]]:
                if not isinstance(val, list):
                    return []
                items: list[dict[str, str]] = []
                for x in val:
                    if isinstance(x, dict) and isinstance(x.get("text"), str) and x["text"].strip():
                        items.append(
                            {
                                "theme": str(x.get("theme") or "emotional_nostalgic"),
                                "text": x["text"].strip(),
                            }
                        )
                return items

            now = datetime.now(timezone.utc)
            kit_data = {
                "writing_style": payload.writing_style.value,
                "post_length": payload.post_length,
                "model": model,
                "creative_titles": _str_list(raw.get("creative_titles")),
                "instagram_posts": _post_list(raw.get("instagram_posts")),
                "facebook_posts": _post_list(raw.get("facebook_posts")),
                "short_captions": _str_list(raw.get("short_captions")),
                "hashtags": _str_list(raw.get("hashtags")),
                "quotes": _quote_list(raw.get("quotes")),
                "closing_messages": _str_list(raw.get("closing_messages")),
                "updated_at": now,
            }
            self._upsert_creative_kit(trip_id, user_id, kit_data)
            record_story_generation("creative_kit", "success")
            obs.update(output={"titles_count": len(kit_data["creative_titles"])})
            return CreativeKitResponse.model_validate({"trip_id": trip_id, **kit_data})

    # --- Photo-based Social Media Studio & Saved Posts ---

    @staticmethod
    def _to_social_post_response(doc: SocialPostDocument) -> SocialPostResponse:
        if doc.id is None:
            raise ValueError("SocialPost document is missing an ID.")
        return SocialPostResponse(
            id=doc.id,
            user_id=doc.user_id,
            trip_id=doc.trip_id,
            memory_id=doc.memory_id,
            theme=doc.theme,  # type: ignore[arg-type]
            platform=doc.platform,  # type: ignore[arg-type]
            creative_titles=list(doc.creative_titles),
            captions=list(doc.captions),
            hashtags=list(doc.hashtags),
            quotes=list(doc.quotes),
            photo_description=doc.photo_description,
            photo_filename=doc.photo_filename,
            photo_date=doc.photo_date,
            photo_location=doc.photo_location,
            trip_title=doc.trip_title,
            model=doc.model,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
        )

    async def generate_photo_social_content(
        self,
        trip_id: str,
        user_id: str,
        payload: PhotoSocialGenerateRequest,
    ) -> PhotoSocialGenerateResponse:
        """Analyze the selected photo (if needed) and generate photo-grounded social media content."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        try:
            _, model = validate_story_configuration(self.settings)
        except StoryConfigurationError as exc:
            raise _translate_groq_error(exc) from exc

        if not ObjectId.is_valid(payload.memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid photo memory ID format.",
            )

        mem_repo, analysis_repo, hl_repo, loc_repo, _ = self._get_repositories()
        memory = mem_repo.find_by_id(payload.memory_id)
        if memory is None or memory.trip_id != trip_id or memory.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Photo memory not found for this trip.",
            )
        if memory.memory_type != MemoryType.PHOTO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Social Media Studio supports photograph memories.",
            )

        # Ensure the actual photograph is analyzed via Groq Vision if not already completed
        analysis = analysis_repo.find_by_memory_id(payload.memory_id)
        if (
            (analysis is None or analysis.status != AnalysisStatus.COMPLETED)
            and self.vision_service is not None
        ):
            try:
                await self.vision_service.analyze_memory(payload.memory_id, user_id)
            except HTTPException as exc:
                if exc.status_code != status.HTTP_409_CONFLICT:
                    logger.warning(
                        "Vision analysis skipped for social studio photo %s (status=%s).",
                        payload.memory_id,
                        exc.status_code,
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Vision analysis skipped for social studio photo %s (%s).",
                    payload.memory_id,
                    type(exc).__name__,
                )
            analysis = analysis_repo.find_by_memory_id(payload.memory_id)

        capture_date, _, ts_source = resolve_effective_timestamp(memory)
        highlight = next(
            (h for h in hl_repo.list_by_trip(trip_id, user_id) if h.memory_id == payload.memory_id),
            None,
        )
        manual_location = next(
            (loc for loc in loc_repo.list_by_trip(trip_id, user_id) if loc.memory_id == payload.memory_id),
            None,
        )

        fact = self._build_memory_fact(
            memory=memory,
            capture_date=capture_date,
            timestamp_source=ts_source,
            analysis=analysis,
            highlight=highlight,
            manual_location=manual_location,
        )
        verified_loc = fact.get("verified_facts", {}).get("location") or {}
        photo_location = verified_loc.get("name") if isinstance(verified_loc, dict) else None
        if not photo_location and isinstance(verified_loc, dict) and verified_loc.get("latitude") is not None:
            photo_location = f"{verified_loc['latitude']:.4f}, {verified_loc['longitude']:.4f}"

        photo_context = {
            "trip": {
                "title": trip.title,
                "destination": trip.destination,
                "start_date": trip.start_date.isoformat(),
                "end_date": trip.end_date.isoformat(),
            },
            "photo": fact,
        }

        try:
            raw = await self.story_client.generate_photo_social_content(
                photo_context=photo_context,
                theme=payload.theme,
                platform=payload.platform,
                settings=self.settings,
            )
        except (
            StoryConfigurationError,
            StoryRateLimitError,
            StoryTimeoutError,
            StoryProviderError,
        ) as exc:
            raise _translate_groq_error(exc) from exc

        def _clean_list(val: Any) -> list[str]:
            if not isinstance(val, list):
                return []
            return [str(x).strip() for x in val if isinstance(x, str) and x.strip()]

        hashtags = [
            tag if tag.startswith("#") else f"#{tag.lstrip('#')}"
            for tag in _clean_list(raw.get("hashtags"))
        ]
        desc = str(raw.get("photo_description") or "").strip()
        if not desc and analysis and analysis.result:
            desc = str(
                analysis.result.get("scene_description")
                or analysis.result.get("caption")
                or ""
            ).strip()

        return PhotoSocialGenerateResponse(
            trip_id=trip_id,
            memory_id=payload.memory_id,
            theme=payload.theme,
            platform=payload.platform,
            model=model,
            creative_titles=_clean_list(raw.get("creative_titles")),
            captions=_clean_list(raw.get("captions")),
            hashtags=hashtags,
            quotes=_clean_list(raw.get("quotes")),
            photo_description=desc,
            photo_filename=memory.original_filename,
            photo_date=capture_date.isoformat(),
            photo_location=photo_location,
            trip_title=trip.title,
        )

    def list_social_posts(self, trip_id: str, user_id: str) -> list[SocialPostResponse]:
        self.trip_service.get_trip(trip_id, user_id)
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        from app.services.storytelling.social_post_repository import SocialPostRepository

        repo = SocialPostRepository(self.database)
        return [self._to_social_post_response(doc) for doc in repo.list_by_trip(trip_id, user_id)]

    def save_social_post(
        self, trip_id: str, user_id: str, payload: SocialPostSaveRequest
    ) -> SocialPostResponse:
        trip = self.trip_service.get_trip(trip_id, user_id)
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        from app.services.storytelling.social_post_repository import SocialPostRepository

        now = datetime.now(timezone.utc)
        doc = SocialPostDocument(
            user_id=user_id,
            trip_id=trip_id,
            memory_id=payload.memory_id,
            theme=payload.theme,
            platform=payload.platform,
            creative_titles=[t.strip() for t in payload.creative_titles if t.strip()],
            captions=[c.strip() for c in payload.captions if c.strip()],
            hashtags=[h.strip() for h in payload.hashtags if h.strip()],
            quotes=[q.strip() for q in payload.quotes if q.strip()],
            photo_description=payload.photo_description.strip(),
            photo_filename=payload.photo_filename,
            photo_date=payload.photo_date,
            photo_location=payload.photo_location,
            trip_title=payload.trip_title or trip.title,
            model=payload.model,
            created_at=now,
            updated_at=now,
        )
        repo = SocialPostRepository(self.database)
        created = repo.create(doc)
        return self._to_social_post_response(created)

    def update_social_post(
        self, trip_id: str, post_id: str, user_id: str, payload: SocialPostUpdateRequest
    ) -> SocialPostResponse:
        self.trip_service.get_trip(trip_id, user_id)
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        from app.services.storytelling.social_post_repository import SocialPostRepository

        updates = payload.model_dump(exclude_none=True)
        repo = SocialPostRepository(self.database)
        updated = repo.update(trip_id, post_id, user_id, updates)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Saved social post not found.",
            )
        return self._to_social_post_response(updated)

    def delete_social_post(self, trip_id: str, post_id: str, user_id: str) -> None:
        self.trip_service.get_trip(trip_id, user_id)
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        from app.services.storytelling.social_post_repository import SocialPostRepository

        repo = SocialPostRepository(self.database)
        if not repo.delete(trip_id, post_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Saved social post not found.",
            )
