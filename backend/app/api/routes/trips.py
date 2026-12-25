"""Travel Management (trip CRUD) API routes."""

from fastapi import APIRouter, Depends, Response, status

from app.controllers.trip_controller import (
    create_trip,
    delete_trip,
    get_trip,
    list_trips,
    update_trip,
)
from app.schemas.auth import UserResponse
from app.schemas.trip import TripCreateRequest, TripResponse, TripUpdateRequest
from app.services.auth.dependencies import get_current_user
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService

router = APIRouter(prefix="/api/trips", tags=["Trips"])


@router.post(
    "",
    response_model=TripResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new trip",
)
def create_user_trip(
    payload: TripCreateRequest,
    current_user: UserResponse = Depends(get_current_user),
    trip_service: TripService = Depends(get_trip_service),
) -> TripResponse:
    """Create a trip associated with the currently authenticated user."""
    return create_trip(payload, current_user.id, trip_service)


@router.get(
    "",
    response_model=list[TripResponse],
    status_code=status.HTTP_200_OK,
    summary="List trips for the authenticated user",
)
def list_user_trips(
    current_user: UserResponse = Depends(get_current_user),
    trip_service: TripService = Depends(get_trip_service),
) -> list[TripResponse]:
    """Return all trips owned by the authenticated user, sorted by start date descending."""
    return list_trips(current_user.id, trip_service)


@router.get(
    "/{trip_id}",
    response_model=TripResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a trip by ID",
)
def get_user_trip(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    trip_service: TripService = Depends(get_trip_service),
) -> TripResponse:
    """Return details for a single trip owned by the authenticated user."""
    return get_trip(trip_id, current_user.id, trip_service)


@router.put(
    "/{trip_id}",
    response_model=TripResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a trip by ID",
)
def update_user_trip(
    trip_id: str,
    payload: TripUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    trip_service: TripService = Depends(get_trip_service),
) -> TripResponse:
    """Update a trip owned by the authenticated user."""
    return update_trip(trip_id, payload, current_user.id, trip_service)


@router.delete(
    "/{trip_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a trip by ID",
)
def delete_user_trip(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    trip_service: TripService = Depends(get_trip_service),
) -> Response:
    """Delete a trip owned by the authenticated user."""
    delete_trip(trip_id, current_user.id, trip_service)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
