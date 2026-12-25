"""Controller functions for Travel Management endpoints."""

from app.schemas.trip import TripCreateRequest, TripResponse, TripUpdateRequest
from app.services.trips.trip_service import TripService


def create_trip(
    payload: TripCreateRequest,
    user_id: str,
    trip_service: TripService,
) -> TripResponse:
    """Coordinate creating a trip for the authenticated user."""
    return trip_service.create_trip(payload, user_id)


def list_trips(user_id: str, trip_service: TripService) -> list[TripResponse]:
    """Coordinate listing all trips for the authenticated user."""
    return trip_service.list_trips(user_id)


def get_trip(
    trip_id: str,
    user_id: str,
    trip_service: TripService,
) -> TripResponse:
    """Coordinate retrieving a single trip owned by the authenticated user."""
    return trip_service.get_trip(trip_id, user_id)


def update_trip(
    trip_id: str,
    payload: TripUpdateRequest,
    user_id: str,
    trip_service: TripService,
) -> TripResponse:
    """Coordinate updating a trip owned by the authenticated user."""
    return trip_service.update_trip(trip_id, payload, user_id)


def delete_trip(
    trip_id: str,
    user_id: str,
    trip_service: TripService,
) -> None:
    """Coordinate deleting a trip owned by the authenticated user."""
    trip_service.delete_trip(trip_id, user_id)
