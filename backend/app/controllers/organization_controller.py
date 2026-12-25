"""Controller functions for Intelligent Travel Memory Organization endpoints."""

from app.schemas.organization import (
    AlbumResponse,
    DuplicateReportResponse,
    TimelineDayGroup,
    TripOrganizationResponse,
)
from app.services.organization.organization_service import OrganizationService


def organize_trip(
    trip_id: str,
    user_id: str,
    organization_service: OrganizationService,
) -> TripOrganizationResponse:
    """Coordinate organizing or reorganizing memories for a trip."""
    return organization_service.organize_trip(trip_id, user_id)


def get_trip_organization(
    trip_id: str,
    user_id: str,
    organization_service: OrganizationService,
) -> TripOrganizationResponse:
    """Coordinate retrieving stored organization results for a trip."""
    return organization_service.get_organization(trip_id, user_id)


def get_trip_timeline(
    trip_id: str,
    user_id: str,
    organization_service: OrganizationService,
) -> list[TimelineDayGroup]:
    """Coordinate retrieving the chronological day-wise timeline for a trip."""
    return organization_service.get_timeline(trip_id, user_id)


def get_trip_albums(
    trip_id: str,
    user_id: str,
    organization_service: OrganizationService,
) -> list[AlbumResponse]:
    """Coordinate retrieving generated albums for a trip."""
    return organization_service.get_albums(trip_id, user_id)


def get_trip_album(
    trip_id: str,
    album_id: str,
    user_id: str,
    organization_service: OrganizationService,
) -> AlbumResponse:
    """Coordinate retrieving a single generated album for a trip."""
    return organization_service.get_album_by_id(trip_id, album_id, user_id)


def get_trip_duplicates(
    trip_id: str,
    user_id: str,
    organization_service: OrganizationService,
) -> DuplicateReportResponse:
    """Coordinate retrieving exact duplicate groups and similarity status for a trip."""
    return organization_service.get_duplicates(trip_id, user_id)
