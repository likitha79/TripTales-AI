"""API routes for Module 8: Digital Travel Journal and PDF Export."""

from fastapi import APIRouter, Depends, Response, status

from app.controllers.journal_controller import (
    add_journal_photo,
    create_trip_journal,
    delete_trip_journal,
    export_trip_journal_pdf,
    get_trip_journal,
    list_trip_journals,
    remove_journal_photo,
    update_trip_journal,
)
from app.schemas.auth import UserResponse
from app.schemas.journal import (
    JournalCreateRequest,
    JournalPhotoAddRequest,
    JournalUpdateRequest,
    TravelJournalResponse,
)
from app.services.auth.dependencies import get_current_user
from app.services.journal.dependencies import get_journal_service
from app.services.journal.journal_service import JournalService

router = APIRouter(prefix="/api/trips/{trip_id}/journals", tags=["Digital Travel Journal"])


@router.post(
    "",
    response_model=TravelJournalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a digital travel journal for a trip",
)
def create_journal(
    trip_id: str,
    payload: JournalCreateRequest,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> TravelJournalResponse:
    """Create a customizable digital journal from stored trip, memory, and story data."""
    return create_trip_journal(trip_id, current_user.id, payload, journal_service)


@router.get(
    "",
    response_model=list[TravelJournalResponse],
    status_code=status.HTTP_200_OK,
    summary="List digital travel journals for a trip",
)
def read_journals(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> list[TravelJournalResponse]:
    """List all digital journals owned by the authenticated user for a trip."""
    return list_trip_journals(trip_id, current_user.id, journal_service)


@router.get(
    "/{journal_id}",
    response_model=TravelJournalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a digital travel journal",
)
def read_journal(
    trip_id: str,
    journal_id: str,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> TravelJournalResponse:
    """Retrieve a digital travel journal owned by the authenticated user."""
    return get_trip_journal(trip_id, journal_id, current_user.id, journal_service)


@router.get(
    "/{journal_id}/preview",
    response_model=TravelJournalResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview a digital travel journal before PDF export",
)
def preview_journal(
    trip_id: str,
    journal_id: str,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> TravelJournalResponse:
    """Return the structured journal preview payload prior to PDF export."""
    return get_trip_journal(trip_id, journal_id, current_user.id, journal_service)


@router.put(
    "/{journal_id}",
    response_model=TravelJournalResponse,
    status_code=status.HTTP_200_OK,
    summary="Customize a digital travel journal",
)
def customize_journal(
    trip_id: str,
    journal_id: str,
    payload: JournalUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> TravelJournalResponse:
    """Update theme, title, intro, cover photo, chapter order, text, or captions."""
    return update_trip_journal(trip_id, journal_id, current_user.id, payload, journal_service)


@router.post(
    "/{journal_id}/photos",
    response_model=TravelJournalResponse,
    status_code=status.HTTP_200_OK,
    summary="Add a trip photo to a journal",
)
def append_journal_photo(
    trip_id: str,
    journal_id: str,
    payload: JournalPhotoAddRequest,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> TravelJournalResponse:
    """Add an owned photo memory to a journal chapter."""
    return add_journal_photo(trip_id, journal_id, current_user.id, payload, journal_service)


@router.delete(
    "/{journal_id}/photos/{memory_id}",
    response_model=TravelJournalResponse,
    status_code=status.HTTP_200_OK,
    summary="Remove a photo from a journal",
)
def detach_journal_photo(
    trip_id: str,
    journal_id: str,
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> TravelJournalResponse:
    """Remove a photo from the journal without deleting the original memory."""
    return remove_journal_photo(trip_id, journal_id, memory_id, current_user.id, journal_service)


@router.get(
    "/{journal_id}/export/pdf",
    status_code=status.HTTP_200_OK,
    summary="Export a digital travel journal as a formatted PDF",
)
def download_journal_pdf(
    trip_id: str,
    journal_id: str,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> Response:
    """Generate and download a formatted PDF for an owned digital travel journal."""
    pdf_bytes, filename = export_trip_journal_pdf(
        trip_id, journal_id, current_user.id, journal_service
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.delete(
    "/{journal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a digital travel journal",
)
def remove_journal(
    trip_id: str,
    journal_id: str,
    current_user: UserResponse = Depends(get_current_user),
    journal_service: JournalService = Depends(get_journal_service),
) -> Response:
    """Delete a digital travel journal without deleting trip memories or stories."""
    delete_trip_journal(trip_id, journal_id, current_user.id, journal_service)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
