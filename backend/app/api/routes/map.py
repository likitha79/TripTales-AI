"""Interactive Travel Map and Location Management API routes."""

from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status

from app.controllers.map_controller import (
    delete_memory_location,
    get_trip_map_data,
    list_trip_locations,
    upsert_memory_location,
)
from app.models.location import LocationSource
from app.schemas.auth import UserResponse
from app.schemas.location import (
    LocationUpsertRequest,
    MemoryLocationResponse,
    TripMapResponse,
)
from app.services.auth.dependencies import get_current_user
from app.services.travel_map.dependencies import get_travel_map_service
from app.services.travel_map.map_service import TravelMapService

router = APIRouter(prefix="/api/trips/{trip_id}", tags=["Travel Map"])


@router.get(
    "/map",
    response_model=TripMapResponse,
    status_code=status.HTTP_200_OK,
    summary="Get interactive travel map data for a trip",
)
def read_trip_map(
    trip_id: str,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    activity: str | None = Query(default=None),
    location_source: LocationSource | None = Query(default=None),
    current_user: UserResponse = Depends(get_current_user),
    map_service: TravelMapService = Depends(get_travel_map_service),
) -> TripMapResponse:
    """Return map markers, nearby clusters, and unlocated memories for an owned trip."""
    return get_trip_map_data(
        trip_id=trip_id,
        user_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        activity=activity,
        location_source=location_source,
        map_service=map_service,
    )


@router.get(
    "/locations",
    response_model=list[MemoryLocationResponse],
    status_code=status.HTTP_200_OK,
    summary="List effective locations for all memories in a trip",
)
def read_trip_locations(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    map_service: TravelMapService = Depends(get_travel_map_service),
) -> list[MemoryLocationResponse]:
    """List effective location records for an owned trip."""
    return list_trip_locations(trip_id, current_user.id, map_service)


@router.post(
    "/memories/{memory_id}/location",
    response_model=MemoryLocationResponse,
    status_code=status.HTTP_200_OK,
    summary="Add or set a manual location for a memory",
)
def create_memory_location(
    trip_id: str,
    memory_id: str,
    payload: LocationUpsertRequest,
    current_user: UserResponse = Depends(get_current_user),
    map_service: TravelMapService = Depends(get_travel_map_service),
) -> MemoryLocationResponse:
    """Set a manual location for an owned memory."""
    return upsert_memory_location(trip_id, memory_id, current_user.id, payload, map_service)


@router.put(
    "/memories/{memory_id}/location",
    response_model=MemoryLocationResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a manual location for a memory",
)
def update_memory_location(
    trip_id: str,
    memory_id: str,
    payload: LocationUpsertRequest,
    current_user: UserResponse = Depends(get_current_user),
    map_service: TravelMapService = Depends(get_travel_map_service),
) -> MemoryLocationResponse:
    """Update a manual location for an owned memory."""
    return upsert_memory_location(trip_id, memory_id, current_user.id, payload, map_service)


@router.delete(
    "/memories/{memory_id}/location",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a manual location override for a memory",
)
def remove_memory_location(
    trip_id: str,
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    map_service: TravelMapService = Depends(get_travel_map_service),
) -> Response:
    """Remove only the manual location override; never deletes media or EXIF metadata."""
    delete_memory_location(trip_id, memory_id, current_user.id, map_service)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
