"""Service layer for Smart Memory Highlights generation, ranking, and user selection."""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.highlight import (
    HighlightDocument,
    RecommendationStatus,
    UserSelectionStatus,
)
from app.models.memory import MemoryType
from app.schemas.highlight import (
    DayHighlightsResponse,
    HighlightItemResponse,
    QualityBreakdown,
    TripHighlightsResponse,
)
from app.services.computer_vision.analysis_repository import ImageAnalysisRepository
from app.services.media.memory_repository import MemoryRepository
from app.services.organization.organizer import resolve_effective_timestamp
from app.services.smart_highlights.highlight_repository import HighlightRepository
from app.services.smart_highlights.quality import assess_photo_quality
from app.services.smart_highlights.ranking import rank_trip_highlights
from app.services.trips.trip_service import TripService


def _to_item_response(doc: HighlightDocument) -> HighlightItemResponse:
    """Map a HighlightDocument to a public HighlightItemResponse."""
    if doc.id is None:
        raise ValueError("Highlight document is missing an ID.")
    return HighlightItemResponse(
        id=doc.id,
        trip_id=doc.trip_id,
        user_id=doc.user_id,
        memory_id=doc.memory_id,
        day_number=doc.day_number,
        travel_date=doc.travel_date,
        quality_score=doc.quality_score,
        scene_importance_score=doc.scene_importance_score,
        diversity_score=doc.diversity_score,
        metadata_score=doc.metadata_score,
        final_score=doc.final_score,
        quality_breakdown=QualityBreakdown.model_validate(doc.quality_breakdown),
        reasons=doc.reasons,
        recommendation_status=doc.recommendation_status,
        user_selection_status=doc.user_selection_status,
        replaced_by_memory_id=doc.replaced_by_memory_id,
        generated_at=doc.generated_at,
        updated_at=doc.updated_at,
    )


def _group_by_day(
    trip_id: str,
    docs: list[HighlightDocument],
    count_per_day: int,
) -> TripHighlightsResponse:
    """Group persisted highlight records into day-wise recommendations and candidates."""
    by_day: dict[int, list[HighlightDocument]] = defaultdict(list)
    for doc in docs:
        by_day[doc.day_number].append(doc)

    days: list[DayHighlightsResponse] = []
    total_recommended = 0
    total_accepted = 0

    for day_num in sorted(by_day.keys()):
        day_docs = sorted(by_day[day_num], key=lambda d: (-d.final_score, d.memory_id))
        recommended: list[HighlightItemResponse] = []
        candidates: list[HighlightItemResponse] = []

        for doc in day_docs:
            item = _to_item_response(doc)
            if doc.user_selection_status == UserSelectionStatus.ACCEPTED:
                total_accepted += 1
            if (
                doc.recommendation_status == RecommendationStatus.RECOMMENDED
                or doc.user_selection_status == UserSelectionStatus.ACCEPTED
            ) and doc.user_selection_status not in (
                UserSelectionStatus.REJECTED,
                UserSelectionStatus.REPLACED,
            ):
                recommended.append(item)
            else:
                candidates.append(item)

        total_recommended += len(recommended)
        days.append(
            DayHighlightsResponse(
                day_number=day_num,
                travel_date=day_docs[0].travel_date,
                recommended=recommended,
                candidates=candidates,
            )
        )

    return TripHighlightsResponse(
        trip_id=trip_id,
        count_per_day=count_per_day,
        total_recommended=total_recommended,
        total_accepted=total_accepted,
        days=days,
    )


class HighlightService:
    """Coordinates highlight generation, persistence, and user accept/reject/replace actions."""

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
    ) -> tuple[MemoryRepository, ImageAnalysisRepository, HighlightRepository]:
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return (
            MemoryRepository(self.database),
            ImageAnalysisRepository(self.database),
            HighlightRepository(self.database),
        )

    def generate_highlights(
        self,
        trip_id: str,
        user_id: str,
        count_per_day: int | None = None,
        preserve_user_decisions: bool = True,
    ) -> TripHighlightsResponse:
        """Generate or idempotently regenerate day-wise smart photo highlights."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        memory_repo, analysis_repo, highlight_repo = self._get_repositories()

        effective_count = (
            count_per_day if count_per_day is not None else self.settings.highlight_default_per_day
        )

        memories = memory_repo.list_by_trip(trip_id, user_id)
        analyses = analysis_repo.list_by_trip(trip_id, user_id)
        analyses_by_memory_id = {a.memory_id: a for a in analyses}

        ranked = rank_trip_highlights(
            trip=trip,
            memories=memories,
            analyses_by_memory_id=analyses_by_memory_id,
            upload_root=self.settings.upload_root_path,
            count_per_day=effective_count,
            blur_variance_reference=self.settings.highlight_blur_variance_reference,
            resolution_megapixels_reference=self.settings.highlight_resolution_megapixels_reference,
            quality_weight=self.settings.highlight_quality_weight,
            importance_weight=self.settings.highlight_importance_weight,
            diversity_weight=self.settings.highlight_diversity_weight,
            metadata_weight=self.settings.highlight_metadata_weight,
        )

        existing_docs = highlight_repo.list_by_trip(trip_id, user_id)
        existing_by_memory_id = {doc.memory_id: doc for doc in existing_docs}

        now = datetime.now(timezone.utc)
        persisted: list[HighlightDocument] = []

        for cand in ranked:
            assert cand.memory.id is not None
            existing = existing_by_memory_id.get(cand.memory.id)

            rec_status = (
                RecommendationStatus.RECOMMENDED
                if cand.is_recommended
                else RecommendationStatus.CANDIDATE
            )
            sel_status = UserSelectionStatus.PENDING
            replaced_by: str | None = None

            if (
                preserve_user_decisions
                and existing is not None
                and existing.user_selection_status != UserSelectionStatus.PENDING
            ):
                sel_status = existing.user_selection_status
                replaced_by = existing.replaced_by_memory_id
                if sel_status == UserSelectionStatus.ACCEPTED:
                    rec_status = RecommendationStatus.RECOMMENDED
                elif sel_status in (UserSelectionStatus.REJECTED, UserSelectionStatus.REPLACED):
                    rec_status = RecommendationStatus.CANDIDATE

            doc = HighlightDocument(
                user_id=user_id,
                trip_id=trip_id,
                memory_id=cand.memory.id,
                day_number=cand.day_number,
                travel_date=cand.travel_date,
                quality_score=cand.quality.quality_score,
                scene_importance_score=cand.scene_importance_score,
                diversity_score=cand.diversity_score,
                metadata_score=cand.metadata_score,
                final_score=cand.final_score,
                quality_breakdown=cand.quality.to_breakdown_dict(),
                reasons=cand.reasons,
                recommendation_status=rec_status,
                user_selection_status=sel_status,
                replaced_by_memory_id=replaced_by,
                generated_at=now,
                updated_at=now,
            )
            persisted.append(highlight_repo.upsert_highlight(doc))

        return _group_by_day(trip_id, persisted, effective_count)

    def get_highlights(self, trip_id: str, user_id: str) -> TripHighlightsResponse:
        """Retrieve all generated highlights for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        _, _, highlight_repo = self._get_repositories()
        docs = highlight_repo.list_by_trip(trip_id, user_id)
        return _group_by_day(trip_id, docs, self.settings.highlight_default_per_day)

    def get_day_highlights(
        self,
        trip_id: str,
        day_number: int,
        user_id: str,
    ) -> DayHighlightsResponse:
        """Retrieve highlights for a specific travel day of an owned trip."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        if day_number < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="day_number must be at least 1.",
            )
        _, _, highlight_repo = self._get_repositories()
        docs = highlight_repo.list_by_trip(trip_id, user_id, day_number=day_number)
        if not docs:
            return DayHighlightsResponse(
                day_number=day_number,
                travel_date=trip.start_date,
                recommended=[],
                candidates=[],
            )
        grouped = _group_by_day(trip_id, docs, self.settings.highlight_default_per_day)
        return grouped.days[0]

    def accept_highlight(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> HighlightItemResponse:
        """Mark a recommended or candidate highlight (or unscored trip photo) as accepted by the user."""
        trip = self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        memory_repo, _, highlight_repo = self._get_repositories()
        updated = highlight_repo.update_selection(
            trip_id=trip_id,
            memory_id=memory_id,
            user_id=user_id,
            user_selection_status=UserSelectionStatus.ACCEPTED,
            recommendation_status=RecommendationStatus.RECOMMENDED,
            replaced_by_memory_id=None,
        )
        if updated is None:
            memory = memory_repo.find_by_id(memory_id)
            if memory is None or memory.trip_id != trip_id or memory.user_id != user_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Highlight record not found for this trip.",
                )
            if memory.memory_type != MemoryType.PHOTO:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Only photo memories can be added to highlights.",
                )
            eff_date, _, _ = resolve_effective_timestamp(memory)
            if trip.start_date <= eff_date <= trip.end_date:
                day_number = (eff_date - trip.start_date).days + 1
                travel_date = eff_date
            elif memory.trip_day_number is not None and memory.trip_day_date is not None:
                day_number = memory.trip_day_number
                travel_date = memory.trip_day_date
            else:
                clamped = min(max(eff_date, trip.start_date), trip.end_date)
                day_number = (clamped - trip.start_date).days + 1
                travel_date = clamped

            quality = assess_photo_quality(
                upload_root=self.settings.upload_root_path,
                storage_path=memory.storage_path,
                blur_variance_reference=self.settings.highlight_blur_variance_reference,
                resolution_megapixels_reference=self.settings.highlight_resolution_megapixels_reference,
            )
            now = datetime.now(timezone.utc)
            doc = HighlightDocument(
                user_id=user_id,
                trip_id=trip_id,
                memory_id=memory_id,
                day_number=day_number,
                travel_date=travel_date,
                quality_score=quality.quality_score,
                scene_importance_score=0.0,
                diversity_score=0.0,
                metadata_score=0.0,
                final_score=quality.quality_score,
                quality_breakdown=quality.to_breakdown_dict(),
                reasons=["Manually selected by you"],
                recommendation_status=RecommendationStatus.RECOMMENDED,
                user_selection_status=UserSelectionStatus.ACCEPTED,
                replaced_by_memory_id=None,
                generated_at=now,
                updated_at=now,
            )
            updated = highlight_repo.upsert_highlight(doc)
        return _to_item_response(updated)

    def reject_highlight(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> HighlightItemResponse:
        """Mark a highlight recommendation as rejected by the user."""
        self.trip_service.get_trip(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        _, _, highlight_repo = self._get_repositories()
        updated = highlight_repo.update_selection(
            trip_id=trip_id,
            memory_id=memory_id,
            user_id=user_id,
            user_selection_status=UserSelectionStatus.REJECTED,
            recommendation_status=RecommendationStatus.CANDIDATE,
            replaced_by_memory_id=None,
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Highlight record not found for this trip.",
            )
        return _to_item_response(updated)

    def replace_highlight(
        self,
        trip_id: str,
        day_number: int,
        old_memory_id: str,
        new_memory_id: str,
        user_id: str,
    ) -> DayHighlightsResponse:
        """Replace a highlight on a travel day with another eligible photo from the same trip/day."""
        self.trip_service.get_trip(trip_id, user_id)
        if day_number < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="day_number must be at least 1.",
            )
        if not ObjectId.is_valid(old_memory_id) or not ObjectId.is_valid(new_memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        if old_memory_id == new_memory_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Replacement memory ID must differ from the existing memory ID.",
            )

        _, _, highlight_repo = self._get_repositories()
        old_doc = highlight_repo.find_by_trip_and_memory(trip_id, old_memory_id, user_id)
        new_doc = highlight_repo.find_by_trip_and_memory(trip_id, new_memory_id, user_id)

        if old_doc is None or new_doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Highlight record not found for this trip.",
            )
        if old_doc.day_number != day_number or new_doc.day_number != day_number:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Both memories must belong to the specified travel day.",
            )
        if not new_doc.quality_breakdown.get("is_readable", True):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Replacement image is unreadable or corrupt.",
            )

        highlight_repo.update_selection(
            trip_id=trip_id,
            memory_id=old_memory_id,
            user_id=user_id,
            user_selection_status=UserSelectionStatus.REPLACED,
            recommendation_status=RecommendationStatus.CANDIDATE,
            replaced_by_memory_id=new_memory_id,
        )
        highlight_repo.update_selection(
            trip_id=trip_id,
            memory_id=new_memory_id,
            user_id=user_id,
            user_selection_status=UserSelectionStatus.ACCEPTED,
            recommendation_status=RecommendationStatus.RECOMMENDED,
            replaced_by_memory_id=None,
        )
        return self.get_day_highlights(trip_id, day_number, user_id)

    def get_accepted_highlights(
        self,
        trip_id: str,
        user_id: str,
    ) -> list[HighlightItemResponse]:
        """Retrieve all user-accepted highlights for an owned trip."""
        self.trip_service.get_trip(trip_id, user_id)
        _, _, highlight_repo = self._get_repositories()
        docs = highlight_repo.list_by_trip(trip_id, user_id)
        return [
            _to_item_response(doc)
            for doc in docs
            if doc.user_selection_status == UserSelectionStatus.ACCEPTED
        ]
