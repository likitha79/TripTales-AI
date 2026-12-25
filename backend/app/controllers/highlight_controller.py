"""Controller functions for Smart Memory Highlights endpoints."""

from app.schemas.highlight import (
    DayHighlightsResponse,
    HighlightGenerateRequest,
    HighlightItemResponse,
    HighlightReplaceRequest,
    TripHighlightsResponse,
)
from app.services.smart_highlights.highlight_service import HighlightService


def generate_trip_highlights(
    trip_id: str,
    user_id: str,
    payload: HighlightGenerateRequest | None,
    highlight_service: HighlightService,
) -> TripHighlightsResponse:
    """Coordinate generating or regenerating day-wise highlights for a trip."""
    count_per_day = payload.count_per_day if payload is not None else None
    preserve = payload.preserve_user_decisions if payload is not None else True
    return highlight_service.generate_highlights(
        trip_id=trip_id,
        user_id=user_id,
        count_per_day=count_per_day,
        preserve_user_decisions=preserve,
    )


def get_trip_highlights(
    trip_id: str,
    user_id: str,
    highlight_service: HighlightService,
) -> TripHighlightsResponse:
    """Coordinate retrieving all highlights for a trip."""
    return highlight_service.get_highlights(trip_id, user_id)


def get_day_highlights(
    trip_id: str,
    day_number: int,
    user_id: str,
    highlight_service: HighlightService,
) -> DayHighlightsResponse:
    """Coordinate retrieving highlights for a specific travel day."""
    return highlight_service.get_day_highlights(trip_id, day_number, user_id)


def accept_trip_highlight(
    trip_id: str,
    memory_id: str,
    user_id: str,
    highlight_service: HighlightService,
) -> HighlightItemResponse:
    """Coordinate accepting a highlight recommendation."""
    return highlight_service.accept_highlight(trip_id, memory_id, user_id)


def reject_trip_highlight(
    trip_id: str,
    memory_id: str,
    user_id: str,
    highlight_service: HighlightService,
) -> HighlightItemResponse:
    """Coordinate rejecting a highlight recommendation."""
    return highlight_service.reject_highlight(trip_id, memory_id, user_id)


def replace_day_highlight(
    trip_id: str,
    day_number: int,
    payload: HighlightReplaceRequest,
    user_id: str,
    highlight_service: HighlightService,
) -> DayHighlightsResponse:
    """Coordinate replacing a highlight on a travel day."""
    return highlight_service.replace_highlight(
        trip_id=trip_id,
        day_number=day_number,
        old_memory_id=payload.old_memory_id,
        new_memory_id=payload.new_memory_id,
        user_id=user_id,
    )


def get_accepted_trip_highlights(
    trip_id: str,
    user_id: str,
    highlight_service: HighlightService,
) -> list[HighlightItemResponse]:
    """Coordinate retrieving all user-accepted highlights for a trip."""
    return highlight_service.get_accepted_highlights(trip_id, user_id)
