"""Smart Memory Highlights API routes."""

from fastapi import APIRouter, Body, Depends, status

from app.controllers.highlight_controller import (
    accept_trip_highlight,
    generate_trip_highlights,
    get_accepted_trip_highlights,
    get_day_highlights,
    get_trip_highlights,
    reject_trip_highlight,
    replace_day_highlight,
)
from app.schemas.auth import UserResponse
from app.schemas.highlight import (
    DayHighlightsResponse,
    HighlightGenerateRequest,
    HighlightItemResponse,
    HighlightReplaceRequest,
    TripHighlightsResponse,
)
from app.services.auth.dependencies import get_current_user
from app.services.smart_highlights.dependencies import get_highlight_service
from app.services.smart_highlights.highlight_service import HighlightService

router = APIRouter(prefix="/api/trips/{trip_id}/highlights", tags=["Highlights"])


@router.post(
    "/generate",
    response_model=TripHighlightsResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate or regenerate smart photo highlights",
)
def generate_highlights_endpoint(
    trip_id: str,
    payload: HighlightGenerateRequest | None = Body(default=None),
    current_user: UserResponse = Depends(get_current_user),
    highlight_service: HighlightService = Depends(get_highlight_service),
) -> TripHighlightsResponse:
    """Assess photo quality, rank scenes with diversity, and generate day-wise highlights."""
    return generate_trip_highlights(trip_id, current_user.id, payload, highlight_service)


@router.get(
    "",
    response_model=TripHighlightsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get generated highlights for a trip",
)
def read_trip_highlights(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    highlight_service: HighlightService = Depends(get_highlight_service),
) -> TripHighlightsResponse:
    """Retrieve all day-wise highlight recommendations and candidates for an owned trip."""
    return get_trip_highlights(trip_id, current_user.id, highlight_service)


# Registered before /{day_number} so 'accepted' is never parsed as a day integer.
@router.get(
    "/accepted",
    response_model=list[HighlightItemResponse],
    status_code=status.HTTP_200_OK,
    summary="Get user-accepted highlights for a trip",
)
def read_accepted_highlights(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    highlight_service: HighlightService = Depends(get_highlight_service),
) -> list[HighlightItemResponse]:
    """Retrieve all user-accepted highlight photographs for an owned trip."""
    return get_accepted_trip_highlights(trip_id, current_user.id, highlight_service)


@router.get(
    "/{day_number}",
    response_model=DayHighlightsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get highlights for a specific travel day",
)
def read_day_highlights(
    trip_id: str,
    day_number: int,
    current_user: UserResponse = Depends(get_current_user),
    highlight_service: HighlightService = Depends(get_highlight_service),
) -> DayHighlightsResponse:
    """Retrieve highlight recommendations and candidates for a single travel day."""
    return get_day_highlights(trip_id, day_number, current_user.id, highlight_service)


@router.post(
    "/{memory_id}/accept",
    response_model=HighlightItemResponse,
    status_code=status.HTTP_200_OK,
    summary="Accept a recommended highlight",
)
def accept_highlight_endpoint(
    trip_id: str,
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    highlight_service: HighlightService = Depends(get_highlight_service),
) -> HighlightItemResponse:
    """Accept a highlight photograph for an owned trip."""
    return accept_trip_highlight(trip_id, memory_id, current_user.id, highlight_service)


@router.post(
    "/{memory_id}/reject",
    response_model=HighlightItemResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject a recommended highlight",
)
def reject_highlight_endpoint(
    trip_id: str,
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    highlight_service: HighlightService = Depends(get_highlight_service),
) -> HighlightItemResponse:
    """Reject a highlight photograph for an owned trip."""
    return reject_trip_highlight(trip_id, memory_id, current_user.id, highlight_service)


@router.post(
    "/{day_number}/replace",
    response_model=DayHighlightsResponse,
    status_code=status.HTTP_200_OK,
    summary="Replace a highlight on a travel day",
)
def replace_highlight_endpoint(
    trip_id: str,
    day_number: int,
    payload: HighlightReplaceRequest,
    current_user: UserResponse = Depends(get_current_user),
    highlight_service: HighlightService = Depends(get_highlight_service),
) -> DayHighlightsResponse:
    """Replace a highlight with another eligible photo from the same trip and day."""
    return replace_day_highlight(
        trip_id, day_number, payload, current_user.id, highlight_service
    )
