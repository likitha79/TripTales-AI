"""Intelligent Travel Memory Organization API routes."""

from fastapi import APIRouter, Depends, Response, status

from app.controllers.organization_controller import (
    get_trip_album,
    get_trip_albums,
    get_trip_duplicates,
    get_trip_organization,
    get_trip_timeline,
    organize_trip,
)
from app.schemas.auth import UserResponse
from app.schemas.organization import (
    AlbumResponse,
    DuplicateReportResponse,
    PresentationUpdateRequest,
    TimelineDayGroup,
    TravelPresentationResponse,
    TripOrganizationResponse,
)
from app.services.auth.dependencies import get_current_user
from app.services.organization.dependencies import get_organization_service
from app.services.organization.organization_service import OrganizationService

router = APIRouter(prefix="/api/trips/{trip_id}", tags=["Organization"])


@router.post(
    "/organize",
    response_model=TripOrganizationResponse,
    status_code=status.HTTP_200_OK,
    summary="Organize or reorganize trip memories",
)
def organize_trip_memories_endpoint(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> TripOrganizationResponse:
    """Run chronological, location, activity, duplicate, and album organization for an owned trip."""
    return organize_trip(trip_id, current_user.id, organization_service)


@router.get(
    "/organization",
    response_model=TripOrganizationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get stored trip organization",
)
def read_trip_organization(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> TripOrganizationResponse:
    """Retrieve the stored intelligent organization result for an owned trip."""
    return get_trip_organization(trip_id, current_user.id, organization_service)


@router.get(
    "/timeline",
    response_model=list[TimelineDayGroup],
    status_code=status.HTTP_200_OK,
    summary="Get chronological day-wise trip timeline",
)
def read_trip_timeline(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> list[TimelineDayGroup]:
    """Retrieve day-wise chronological memory groupings for an owned trip."""
    return get_trip_timeline(trip_id, current_user.id, organization_service)


@router.get(
    "/albums",
    response_model=list[AlbumResponse],
    status_code=status.HTTP_200_OK,
    summary="List generated trip albums",
)
def read_trip_albums(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> list[AlbumResponse]:
    """Retrieve all generated logical albums for an owned trip."""
    return get_trip_albums(trip_id, current_user.id, organization_service)


@router.get(
    "/albums/{album_id}",
    response_model=AlbumResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a specific generated trip album",
)
def read_trip_album_detail(
    trip_id: str,
    album_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> AlbumResponse:
    """Retrieve a single generated album by ID for an owned trip."""
    return get_trip_album(trip_id, album_id, current_user.id, organization_service)


@router.get(
    "/duplicates",
    response_model=DuplicateReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Get duplicate and similarity report for a trip",
)
def read_trip_duplicates(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> DuplicateReportResponse:
    """Retrieve exact SHA-256 duplicate groups and visual similarity status for an owned trip."""
    return get_trip_duplicates(trip_id, current_user.id, organization_service)


@router.get(
    "/presentation",
    response_model=TravelPresentationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get chronological travel memory presentation and poster state",
)
def read_trip_presentation(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> TravelPresentationResponse:
    """Assemble and return the chronological slideshow presentation and poster settings."""
    return organization_service.get_presentation(trip_id, current_user.id)


@router.put(
    "/presentation",
    response_model=TravelPresentationResponse,
    status_code=status.HTTP_200_OK,
    summary="Save travel presentation theme, quote, and poster customization",
)
def save_trip_presentation(
    trip_id: str,
    payload: PresentationUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> TravelPresentationResponse:
    """Persist presentation theme, closing quotation, and poster settings."""
    return organization_service.update_presentation(trip_id, current_user.id, payload)


@router.get(
    "/presentation/export/pdf",
    status_code=status.HTTP_200_OK,
    summary="Export travel memory presentation as a landscape PDF",
)
def download_presentation_pdf(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    organization_service: OrganizationService = Depends(get_organization_service),
) -> Response:
    """Render and download the trip's slideshow presentation as a PDF."""
    pdf_bytes, filename = organization_service.export_presentation_pdf(
        trip_id, current_user.id
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
