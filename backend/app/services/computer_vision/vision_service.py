"""Business logic for AI-based image understanding on uploaded trip photos."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.models.image_analysis import AnalysisStatus, ImageAnalysisDocument
from app.models.memory import MemoryDocument, MemoryType
from app.schemas.image_analysis import ImageAnalysisResponse, ImageAnalysisResult
from app.services.computer_vision.analysis_repository import ImageAnalysisRepository
from app.services.computer_vision.groq_vision_client import (
    GroqVisionClient,
    VisionConfigurationError,
    VisionModelUnsupportedError,
    VisionProviderError,
    VisionTimeoutError,
    validate_vision_configuration,
)
from app.services.media.memory_repository import MemoryRepository
from app.services.media.storage import resolve_safe_path
from app.services.trips.trip_service import TripService
from app.utils.metrics import record_image_analysis
from app.utils.observability import trace_operation


def _to_analysis_response(doc: ImageAnalysisDocument) -> ImageAnalysisResponse:
    """Map an ImageAnalysisDocument to a public ImageAnalysisResponse."""
    if doc.id is None:
        raise ValueError("ImageAnalysis document is missing an ID.")
    parsed_result = (
        ImageAnalysisResult.model_validate(doc.result) if doc.result is not None else None
    )
    return ImageAnalysisResponse(
        id=doc.id,
        memory_id=doc.memory_id,
        trip_id=doc.trip_id,
        user_id=doc.user_id,
        status=doc.status,
        model=doc.model,
        attempt_count=doc.attempt_count,
        result=parsed_result,
        error_message=doc.error_message,
        analyzed_at=doc.analyzed_at,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


class ComputerVisionService:
    """Coordinates photo validation, ownership checks, Groq Vision analysis, and persistence."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        trip_service: TripService,
        settings: Settings,
        vision_client: GroqVisionClient | None = None,
        embedding_service: Any | None = None,
    ) -> None:
        self.database = database
        self.trip_service = trip_service
        self.settings = settings
        self.vision_client = vision_client or GroqVisionClient()
        self.embedding_service = embedding_service

    def _get_repositories(self) -> tuple[MemoryRepository, ImageAnalysisRepository]:
        """Return memory and analysis repositories backed by the shared MongoDB database."""
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return MemoryRepository(self.database), ImageAnalysisRepository(self.database)

    def _get_owned_photo_memory(
        self,
        memory_repo: MemoryRepository,
        memory_id: str,
        user_id: str,
    ) -> MemoryDocument:
        """Fetch a memory, verify trip ownership, and ensure it is a photo."""
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        memory = memory_repo.find_by_id(memory_id)
        if memory is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found.",
            )

        # Reuse TripService ownership enforcement.
        self.trip_service.get_trip(memory.trip_id, user_id)

        if memory.memory_type != MemoryType.PHOTO:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Image analysis is only supported for photo memories.",
            )
        return memory

    def _resolve_photo_source(self, memory: MemoryDocument) -> tuple[Path | None, str | None]:
        """Locate the uploaded photo on disk or via Cloudinary URL."""
        if memory.storage_path:
            photo_path = resolve_safe_path(self.settings.upload_root_path, memory.storage_path)
            if not photo_path.exists() or not photo_path.is_file():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Uploaded image file is missing or unreadable.",
                )
            return photo_path, None

        if memory.cloudinary_url:
            return None, memory.cloudinary_url

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Uploaded image file is missing.",
        )

    async def analyze_photo_memory(
        self,
        memory_id: str,
        user_id: str,
    ) -> ImageAnalysisResponse:
        """Run Groq Vision analysis on an uploaded photo memory and persist the result."""
        memory_repo, analysis_repo = self._get_repositories()
        memory = self._get_owned_photo_memory(memory_repo, memory_id, user_id)
        photo_path, image_url = self._resolve_photo_source(memory)

        try:
            _, model = validate_vision_configuration(self.settings)
        except VisionModelUnsupportedError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        except VisionConfigurationError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        existing = analysis_repo.find_by_memory_id(memory_id)
        if existing is not None:
            if existing.status == AnalysisStatus.COMPLETED:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Image analysis has already been completed for this memory.",
                )
            if existing.status == AnalysisStatus.PROCESSING:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Image analysis is already in progress for this memory.",
                )
            # Retry path for previously failed analysis.
            retried = analysis_repo.mark_retry_processing(memory_id, model)
            if retried is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Unable to retry image analysis at this time.",
                )
        else:
            now = datetime.now(timezone.utc)
            processing_doc = ImageAnalysisDocument(
                memory_id=memory_id,
                trip_id=memory.trip_id,
                user_id=user_id,
                status=AnalysisStatus.PROCESSING,
                model=model,
                attempt_count=1,
                created_at=now,
                updated_at=now,
            )
            try:
                analysis_repo.create_processing(processing_doc)
            except DuplicateKeyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Image analysis already exists for this memory.",
                ) from exc
            except PyMongoError as exc:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to persist image analysis state.",
                ) from exc

        content_type = memory.content_type or "image/jpeg"
        with trace_operation(
            "vision.analyze_photo_memory",
            trace_name="vision.analyze_photo_memory",
            user_id=user_id,
            input_data={
                "memory_id": memory_id,
                "trip_id": memory.trip_id,
                "content_type": content_type,
            },
            metadata={"model": model, "memory_id": memory_id, "trip_id": memory.trip_id},
        ) as obs:
            try:
                analyze_kwargs: dict[str, Any] = {
                    "image_path": photo_path,
                    "content_type": content_type,
                    "settings": self.settings,
                }
                if image_url is not None:
                    analyze_kwargs["image_url"] = image_url
                result = await self.vision_client.analyze_image(**analyze_kwargs)
            except VisionTimeoutError as exc:
                record_image_analysis("error", error_type="timeout")
                obs.record_error(exc)
                analysis_repo.mark_failed(memory_id, str(exc))
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail=str(exc),
                ) from exc
            except VisionProviderError as exc:
                record_image_analysis("error", error_type="provider_error")
                obs.record_error(exc)
                analysis_repo.mark_failed(memory_id, str(exc))
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=str(exc),
                ) from exc
            except OSError as exc:
                record_image_analysis("error", error_type="file_error")
                obs.record_error(exc, "Uploaded image file could not be read.")
                analysis_repo.mark_failed(memory_id, "Uploaded image file could not be read.")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Uploaded image file could not be read.",
                ) from exc
            except Exception as exc:
                record_image_analysis("error", error_type="unexpected")
                obs.record_error(exc, "Unexpected error during image analysis.")
                analysis_repo.mark_failed(memory_id, "Unexpected error during image analysis.")
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Unexpected error during image analysis.",
                ) from exc

            record_image_analysis("success")
            obs.update(output={"confidence": result.confidence, "caption": result.caption})

        try:
            completed = analysis_repo.mark_completed(
                memory_id=memory_id,
                model=model,
                result=result.model_dump(),
            )
        except PyMongoError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to save completed image analysis.",
            ) from exc

        if completed is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Image analysis record was lost during update.",
            )
        if self.embedding_service is not None:
            self.embedding_service.sync_single_memory_safely(memory.trip_id, memory_id, user_id)
        return _to_analysis_response(completed)

    def get_photo_analysis(self, memory_id: str, user_id: str) -> ImageAnalysisResponse:
        """Retrieve the persisted AI analysis for an owned photo memory."""
        memory_repo, analysis_repo = self._get_repositories()
        self._get_owned_photo_memory(memory_repo, memory_id, user_id)

        analysis = analysis_repo.find_by_memory_id(memory_id)
        if analysis is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Image analysis not found for this memory.",
            )
        return _to_analysis_response(analysis)
