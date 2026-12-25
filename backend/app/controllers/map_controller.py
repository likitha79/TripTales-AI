"""Controller functions for Interactive Travel Map and Location Management endpoints."""

from datetime import date

from app.models.location import LocationSource
from app.schemas.location import (
    LocationUpsertRequest,
    MemoryLocationResponse,
    TripMapResponse,
)
from app.services.travel_map.map_service import TravelMapService


def get_trip_map_data(
    trip_id: str,
    user_id: str,
    start_date: date | None,
    end_date: date | None,
    activity: str | None,
    location_source: LocationSource | None,
    map_service: TravelMapService,
) -> TripMapResponse:
    """Coordinate retrieving map markers, nearby groups, and unlocated memories."""
    return map_service.get_trip_map(
        trip_id=trip_id,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        activity=activity,
        location_source=location_source,
    )


def list_trip_locations(
    trip_id: str,
    user_id: str,
    map_service: TravelMapService,
) -> list[MemoryLocationResponse]:
    """Coordinate listing effective location records for a trip."""
    return map_service.list_trip_locations(trip_id, user_id)


def upsert_memory_location(
    trip_id: str,
    memory_id: str,
    user_id: str,
    payload: LocationUpsertRequest,
    map_service: TravelMapService,
) -> MemoryLocationResponse:
    """Coordinate adding or updating a manual location for a memory."""
    return map_service.upsert_manual_location(trip_id, memory_id, user_id, payload)


def delete_memory_location(
    trip_id: str,
    memory_id: str,
    user_id: str,
    map_service: TravelMapService,
) -> None:
    """Coordinate deleting a manual location override for a memory."""
    map_service.delete_manual_location(trip_id, memory_id, user_id)
