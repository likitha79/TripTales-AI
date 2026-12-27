"""Multimodal memory upload and retrieval API routes."""

from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response

from app.controllers.memory_controller import (
    create_note,
    delete_memory,
    get_memory_media_target,
    list_memories,
    upload_photos,
    upload_video,
)
from app.models.memory import MemoryType
from app.schemas.auth import UserResponse
from app.schemas.memory import MemoryNoteUpdateRequest, MemoryResponse, NoteCreateRequest
from app.services.auth.dependencies import get_current_user
from app.services.media.dependencies import get_media_service
from app.services.media.media_service import MediaService

router = APIRouter(prefix="/api/trips/{trip_id}/memories", tags=["Memories"])


@router.post(
    "/photos",
    response_model=list[MemoryResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Upload one or more travel photos",
)
def upload_trip_photos(
    trip_id: str,
    files: list[UploadFile] = File(...),
    trip_day_number: int | None = Form(default=None, ge=1),
    trip_day_date: date | None = Form(default=None),
    captions: list[str] | None = Form(default=None),
    current_user: UserResponse = Depends(get_current_user),
    media_service: MediaService = Depends(get_media_service),
) -> list[MemoryResponse]:
    """Upload JPEG/JPG/PNG/WEBP photographs and extract EXIF metadata."""
    return upload_photos(
        trip_id,
        current_user.id,
        files,
        media_service,
        trip_day_number=trip_day_number,
        trip_day_date=trip_day_date,
        captions=captions,
    )


@router.post(
    "/videos",
    response_model=MemoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a travel video",
)
def upload_trip_video(
    trip_id: str,
    file: UploadFile = File(...),
    trip_day_number: int | None = Form(default=None, ge=1),
    trip_day_date: date | None = Form(default=None),
    caption: str | None = Form(default=None),
    current_user: UserResponse = Depends(get_current_user),
    media_service: MediaService = Depends(get_media_service),
) -> MemoryResponse:
    """Upload an MP4/MOV video and extract metadata and representative frames."""
    return upload_video(
        trip_id,
        current_user.id,
        file,
        media_service,
        trip_day_number=trip_day_number,
        trip_day_date=trip_day_date,
        caption=caption,
    )


@router.post(
    "/notes",
    response_model=MemoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a personal travel note",
)
def create_trip_note(
    trip_id: str,
    payload: NoteCreateRequest,
    current_user: UserResponse = Depends(get_current_user),
    media_service: MediaService = Depends(get_media_service),
) -> MemoryResponse:
    """Attach a personal text note memory to an owned trip."""
    return create_note(trip_id, current_user.id, payload, media_service)


@router.get(
    "",
    response_model=list[MemoryResponse],
    status_code=status.HTTP_200_OK,
    summary="List memories for a trip",
)
def list_trip_memories(
    trip_id: str,
    memory_type: MemoryType | None = Query(
        default=None,
        description="Optional filter: photo, video, or note.",
    ),
    current_user: UserResponse = Depends(get_current_user),
    media_service: MediaService = Depends(get_media_service),
) -> list[MemoryResponse]:
    """Retrieve all memories for an owned trip, optionally filtered by memory type."""
    return list_memories(trip_id, current_user.id, memory_type, media_service)


@router.get(
    "/{memory_id}/media",
    status_code=status.HTTP_200_OK,
    summary="Serve safe authenticated media or video thumbnail",
)
def read_trip_memory_media(
    trip_id: str,
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    media_service: MediaService = Depends(get_media_service),
) -> Response:
    """Serve an owned photo or video thumbnail from Cloudinary or legacy local storage."""
    provider, target, media_type = get_memory_media_target(
        trip_id, memory_id, current_user.id, media_service
    )
    if provider == "cloudinary":
        import httpx

        try:
            upstream = httpx.get(str(target), timeout=20.0, follow_redirects=True)
            upstream.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to retrieve media from cloud storage.",
            ) from exc
        resolved_type = upstream.headers.get("content-type", media_type).split(";")[0].strip()
        return Response(content=upstream.content, media_type=resolved_type or media_type)

    return FileResponse(path=target, media_type=media_type)


@router.put(
    "/{memory_id}/note",
    response_model=MemoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Add or edit a personal travel note attached to a memory",
)
def put_memory_note(
    trip_id: str,
    memory_id: str,
    payload: MemoryNoteUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    media_service: MediaService = Depends(get_media_service),
) -> MemoryResponse:
    """Attach, update, or clear a personal note on an owned photo, video, or note memory."""
    return media_service.update_memory_note(trip_id, memory_id, current_user.id, payload)


@router.delete(
    "/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned memory and clean up its media and derived records",
)
def remove_trip_memory(
    trip_id: str,
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    media_service: MediaService = Depends(get_media_service),
) -> None:
    """Delete a single photo, video, or note memory owned by the authenticated user."""
    delete_memory(trip_id, memory_id, current_user.id, media_service)
