"""API routes for Module 7: Generative AI Travel Storytelling."""

from fastapi import APIRouter, Depends, Query, Response, status

from app.controllers.story_controller import (
    delete_trip_story,
    edit_trip_story,
    generate_trip_daily_summaries,
    generate_trip_photo_captions,
    generate_trip_story,
    get_trip_story,
    list_trip_stories,
    regenerate_trip_story,
    select_trip_story,
)
from app.schemas.auth import UserResponse
from app.schemas.story import (
    CreativeKitGenerateRequest,
    CreativeKitResponse,
    CreativeKitUpdateRequest,
    DailySummariesGenerateRequest,
    DailySummariesResponse,
    PhotoCaptionsRequest,
    PhotoCaptionsResponse,
    PhotoSocialGenerateRequest,
    PhotoSocialGenerateResponse,
    SocialPostResponse,
    SocialPostSaveRequest,
    SocialPostUpdateRequest,
    StoryEditRequest,
    StoryGenerateRequest,
    StoryRegenerateRequest,
    TravelStoryResponse,
)
from app.services.auth.dependencies import get_current_user
from app.services.storytelling.dependencies import get_storytelling_service
from app.services.storytelling.story_service import StorytellingService

router = APIRouter(prefix="/api/trips/{trip_id}/stories", tags=["Travel Storytelling"])


@router.post(
    "/generate",
    response_model=TravelStoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a grounded travel story for a trip",
)
async def create_story(
    trip_id: str,
    payload: StoryGenerateRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> TravelStoryResponse:
    """Generate a personalized travel story grounded in the trip's verified memories."""
    return await generate_trip_story(trip_id, current_user.id, payload, story_service)


@router.get(
    "",
    response_model=list[TravelStoryResponse],
    status_code=status.HTTP_200_OK,
    summary="List travel story versions for a trip",
)
def read_stories(
    trip_id: str,
    story_group_id: str | None = Query(default=None),
    selected_only: bool = Query(default=False),
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> list[TravelStoryResponse]:
    """List all generated, revised, and final story versions for an owned trip."""
    return list_trip_stories(
        trip_id=trip_id,
        user_id=current_user.id,
        story_group_id=story_group_id,
        selected_only=selected_only,
        story_service=story_service,
    )


@router.post(
    "/daily-summaries",
    response_model=DailySummariesResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate chronological daily travel summaries",
)
async def create_daily_summaries(
    trip_id: str,
    payload: DailySummariesGenerateRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> DailySummariesResponse:
    """Generate individual non-repetitive summaries for each travel day."""
    return await generate_trip_daily_summaries(trip_id, current_user.id, payload, story_service)


@router.post(
    "/captions",
    response_model=PhotoCaptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate grounded captions for selected photos",
)
async def create_photo_captions(
    trip_id: str,
    payload: PhotoCaptionsRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> PhotoCaptionsResponse:
    """Generate personalized captions reusing stored photo analysis without extra vision calls."""
    return await generate_trip_photo_captions(trip_id, current_user.id, payload, story_service)


@router.get(
    "/creative-kit",
    response_model=CreativeKitResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve saved social media posts, creative titles, and quotes",
)
def read_creative_kit(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> CreativeKitResponse:
    """Return persisted social media posts, creative titles, quotes, and closing messages."""
    return story_service.get_creative_kit(trip_id, current_user.id)


@router.post(
    "/creative-kit",
    response_model=CreativeKitResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate social media posts, creative titles, and travel quotes",
)
async def create_creative_kit(
    trip_id: str,
    payload: CreativeKitGenerateRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> CreativeKitResponse:
    """Generate grounded social posts, creative titles, quotes, and closing messages."""
    return await story_service.generate_creative_kit(trip_id, current_user.id, payload)


@router.put(
    "/creative-kit",
    response_model=CreativeKitResponse,
    status_code=status.HTTP_200_OK,
    summary="Save user edits to social media posts, titles, and quotes",
)
def save_creative_kit(
    trip_id: str,
    payload: CreativeKitUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> CreativeKitResponse:
    """Persist user edits to the trip's creative kit."""
    return story_service.update_creative_kit(trip_id, current_user.id, payload)


@router.post(
    "/social-studio/generate",
    response_model=PhotoSocialGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze a selected photo and generate themed social media content",
)
async def generate_photo_social_studio(
    trip_id: str,
    payload: PhotoSocialGenerateRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> PhotoSocialGenerateResponse:
    """Generate photo-grounded titles, captions, hashtags, quotes, and description."""
    return await story_service.generate_photo_social_content(trip_id, current_user.id, payload)


@router.get(
    "/social-posts",
    response_model=list[SocialPostResponse],
    status_code=status.HTTP_200_OK,
    summary="List saved photo-based social media posts for a trip",
)
def list_saved_social_posts(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> list[SocialPostResponse]:
    """Retrieve all saved photo-based social media posts for an owned trip."""
    return story_service.list_social_posts(trip_id, current_user.id)


@router.post(
    "/social-posts",
    response_model=SocialPostResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a created or edited photo-based social media post",
)
def create_saved_social_post(
    trip_id: str,
    payload: SocialPostSaveRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> SocialPostResponse:
    """Persist a photo-based social media post in MongoDB."""
    return story_service.save_social_post(trip_id, current_user.id, payload)


@router.put(
    "/social-posts/{post_id}",
    response_model=SocialPostResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a saved photo-based social media post",
)
def update_saved_social_post(
    trip_id: str,
    post_id: str,
    payload: SocialPostUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> SocialPostResponse:
    """Update an existing saved social media post for an owned trip."""
    return story_service.update_social_post(trip_id, post_id, current_user.id, payload)


@router.delete(
    "/social-posts/{post_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved photo-based social media post",
)
def delete_saved_social_post(
    trip_id: str,
    post_id: str,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> Response:
    """Delete a saved social media post owned by the authenticated user."""
    story_service.delete_social_post(trip_id, post_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{story_id}",
    response_model=TravelStoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a specific travel story version",
)
def read_story(
    trip_id: str,
    story_id: str,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> TravelStoryResponse:
    """Retrieve a specific travel story version owned by the authenticated user."""
    return get_trip_story(trip_id, story_id, current_user.id, story_service)


@router.post(
    "/{story_id}/regenerate",
    response_model=TravelStoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Regenerate a story with a new style or revision instruction",
)
async def regenerate_story(
    trip_id: str,
    story_id: str,
    payload: StoryRegenerateRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> TravelStoryResponse:
    """Create a new story version while preserving the original generated version."""
    return await regenerate_trip_story(trip_id, story_id, current_user.id, payload, story_service)


@router.put(
    "/{story_id}",
    response_model=TravelStoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Edit a travel story into a new revised version",
)
def update_story(
    trip_id: str,
    story_id: str,
    payload: StoryEditRequest,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> TravelStoryResponse:
    """Save user edits as a new revised version without overwriting the original version."""
    return edit_trip_story(trip_id, story_id, current_user.id, payload, story_service)


@router.post(
    "/{story_id}/select",
    response_model=TravelStoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Select a story version as the final version",
)
def select_story(
    trip_id: str,
    story_id: str,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> TravelStoryResponse:
    """Mark a story version as selected/final separately from other generated drafts."""
    return select_trip_story(trip_id, story_id, current_user.id, story_service)


@router.delete(
    "/{story_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a travel story version",
)
def remove_story(
    trip_id: str,
    story_id: str,
    current_user: UserResponse = Depends(get_current_user),
    story_service: StorytellingService = Depends(get_storytelling_service),
) -> Response:
    """Delete a specific travel story version for an owned trip."""
    delete_trip_story(trip_id, story_id, current_user.id, story_service)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
