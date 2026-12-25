"""Controller functions for Module 7: Generative AI Travel Storytelling."""

from app.schemas.story import (
    DailySummariesGenerateRequest,
    DailySummariesResponse,
    PhotoCaptionsRequest,
    PhotoCaptionsResponse,
    StoryEditRequest,
    StoryGenerateRequest,
    StoryRegenerateRequest,
    TravelStoryResponse,
)
from app.services.storytelling.story_service import StorytellingService


async def generate_trip_story(
    trip_id: str,
    user_id: str,
    payload: StoryGenerateRequest,
    story_service: StorytellingService,
) -> TravelStoryResponse:
    """Coordinate generating a grounded travel story for an owned trip."""
    return await story_service.generate_story(trip_id, user_id, payload)


def list_trip_stories(
    trip_id: str,
    user_id: str,
    story_group_id: str | None,
    selected_only: bool,
    story_service: StorytellingService,
) -> list[TravelStoryResponse]:
    """Coordinate listing story versions for an owned trip."""
    return story_service.list_stories(
        trip_id=trip_id,
        user_id=user_id,
        story_group_id=story_group_id,
        selected_only=selected_only,
    )


def get_trip_story(
    trip_id: str,
    story_id: str,
    user_id: str,
    story_service: StorytellingService,
) -> TravelStoryResponse:
    """Coordinate retrieving a single story version."""
    return story_service.get_story(trip_id, story_id, user_id)


async def regenerate_trip_story(
    trip_id: str,
    story_id: str,
    user_id: str,
    payload: StoryRegenerateRequest,
    story_service: StorytellingService,
) -> TravelStoryResponse:
    """Coordinate regenerating a story version with a new style or instruction."""
    return await story_service.regenerate_story(trip_id, story_id, user_id, payload)


def edit_trip_story(
    trip_id: str,
    story_id: str,
    user_id: str,
    payload: StoryEditRequest,
    story_service: StorytellingService,
) -> TravelStoryResponse:
    """Coordinate creating a revised story version from user edits."""
    return story_service.edit_story(trip_id, story_id, user_id, payload)


def select_trip_story(
    trip_id: str,
    story_id: str,
    user_id: str,
    story_service: StorytellingService,
) -> TravelStoryResponse:
    """Coordinate marking a story version as the selected/final version."""
    return story_service.select_story_version(trip_id, story_id, user_id)


def delete_trip_story(
    trip_id: str,
    story_id: str,
    user_id: str,
    story_service: StorytellingService,
) -> None:
    """Coordinate deleting a story version."""
    story_service.delete_story(trip_id, story_id, user_id)


async def generate_trip_daily_summaries(
    trip_id: str,
    user_id: str,
    payload: DailySummariesGenerateRequest,
    story_service: StorytellingService,
) -> DailySummariesResponse:
    """Coordinate generating chronological daily travel summaries."""
    return await story_service.generate_daily_summaries(trip_id, user_id, payload)


async def generate_trip_photo_captions(
    trip_id: str,
    user_id: str,
    payload: PhotoCaptionsRequest,
    story_service: StorytellingService,
) -> PhotoCaptionsResponse:
    """Coordinate generating grounded captions for selected photos."""
    return await story_service.generate_photo_captions(trip_id, user_id, payload)
