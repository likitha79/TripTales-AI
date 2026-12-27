"""Controller functions for multimodal memory upload and retrieval endpoints."""

from datetime import date
from pathlib import Path

from fastapi import UploadFile

from app.models.memory import MemoryType
from app.schemas.memory import MemoryNoteUpdateRequest, MemoryResponse, NoteCreateRequest
from app.services.media.media_service import MediaService


def upload_photos(
    trip_id: str,
    user_id: str,
    files: list[UploadFile],
    media_service: MediaService,
    trip_day_number: int | None = None,
    trip_day_date: date | None = None,
    captions: list[str] | None = None,
) -> list[MemoryResponse]:
    """Coordinate uploading multiple travel photos for a trip."""
    return media_service.upload_photos(
        trip_id,
        user_id,
        files,
        trip_day_number=trip_day_number,
        trip_day_date=trip_day_date,
        captions=captions,
    )


def upload_video(
    trip_id: str,
    user_id: str,
    file: UploadFile,
    media_service: MediaService,
    trip_day_number: int | None = None,
    trip_day_date: date | None = None,
    caption: str | None = None,
) -> MemoryResponse:
    """Coordinate uploading a travel video and extracting representative frames."""
    return media_service.upload_video(
        trip_id,
        user_id,
        file,
        trip_day_number=trip_day_number,
        trip_day_date=trip_day_date,
        caption=caption,
    )


def create_note(
    trip_id: str,
    user_id: str,
    payload: NoteCreateRequest,
    media_service: MediaService,
) -> MemoryResponse:
    """Coordinate adding a personal travel note to a trip."""
    return media_service.create_note(trip_id, user_id, payload)


def list_memories(
    trip_id: str,
    user_id: str,
    memory_type: MemoryType | None,
    media_service: MediaService,
) -> list[MemoryResponse]:
    """Coordinate listing memories for a trip with optional type filtering."""
    return media_service.list_memories(trip_id, user_id, memory_type)


def get_memory_media(
    trip_id: str,
    memory_id: str,
    user_id: str,
    media_service: MediaService,
) -> tuple[Path, str]:
    """Coordinate resolving safe media/thumbnail delivery for an owned memory."""
    return media_service.get_memory_media_path(trip_id, memory_id, user_id)


def get_memory_media_target(
    trip_id: str,
    memory_id: str,
    user_id: str,
    media_service: MediaService,
) -> tuple[str, Path | str, str]:
    """Coordinate resolving either Cloudinary URL or local file path for an owned memory."""
    return media_service.get_memory_media_target(trip_id, memory_id, user_id)


def delete_memory(
    trip_id: str,
    memory_id: str,
    user_id: str,
    media_service: MediaService,
) -> None:
    """Coordinate deleting an owned memory and its associated files and child records."""
    media_service.delete_memory(trip_id, memory_id, user_id)
