"""Pydantic schemas for Generative AI Travel Storytelling endpoints."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.story import StoryStatus, StoryStyle


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class DailySummaryItem(BaseModel):
    """Chronological summary for a single travel day."""

    day_number: int = Field(..., ge=1)
    travel_date: date
    summary: str = Field(..., min_length=1)
    source_memory_ids: list[str] = Field(default_factory=list)
    insufficient_data: bool = False
    is_stale: bool = False
    model: str | None = None
    writing_style: str | None = None
    updated_at: datetime | None = None


class StoryGenerateRequest(BaseModel):
    """Request payload for generating a new travel story."""

    writing_style: StoryStyle = StoryStyle.SIMPLE_PERSONAL_DIARY
    instructions: str | None = Field(default=None, max_length=1000)
    memory_ids: list[str] | None = None
    include_daily_summaries: bool = True

    @field_validator("instructions")
    @classmethod
    def clean_instructions(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class StoryRegenerateRequest(BaseModel):
    """Request payload for regenerating a story with a new style or revision instruction."""

    writing_style: StoryStyle | None = None
    instructions: str | None = Field(default=None, max_length=1000)
    include_daily_summaries: bool = True

    @field_validator("instructions")
    @classmethod
    def clean_instructions(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class StoryEditRequest(BaseModel):
    """Request payload for manually editing a story into a new revised version."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    instructions: str | None = Field(default=None, max_length=1000)
    mark_selected: bool = False

    @field_validator("title", "content", "instructions")
    @classmethod
    def clean_fields(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class DailySummariesGenerateRequest(BaseModel):
    """Request payload for generating standalone chronological daily summaries."""

    writing_style: StoryStyle = StoryStyle.SIMPLE_PERSONAL_DIARY
    instructions: str | None = Field(default=None, max_length=1000)
    day_number: int | None = Field(default=None, ge=1)
    travel_date: date | None = None

    @field_validator("instructions")
    @classmethod
    def clean_instructions(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class DailySummariesResponse(BaseModel):
    """Response payload for daily travel summaries."""

    trip_id: str
    writing_style: StoryStyle
    model: str
    daily_summaries: list[DailySummaryItem] = Field(default_factory=list)


class PhotoCaptionsRequest(BaseModel):
    """Request payload for generating grounded captions for selected photos."""

    memory_ids: list[str] = Field(..., min_length=1, max_length=25)
    writing_style: StoryStyle = StoryStyle.SIMPLE_PERSONAL_DIARY
    instructions: str | None = Field(default=None, max_length=500)

    @field_validator("instructions")
    @classmethod
    def clean_instructions(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class PhotoCaptionItem(BaseModel):
    """Generated grounded caption for a single photo memory."""

    memory_id: str
    caption: str
    based_on_analysis: bool


class PhotoCaptionsResponse(BaseModel):
    """Response payload for personalized photo captions."""

    trip_id: str
    writing_style: StoryStyle
    model: str
    captions: list[PhotoCaptionItem] = Field(default_factory=list)


class TravelStoryResponse(BaseModel):
    """Public representation of a generated, revised, or final travel story version."""

    id: str
    user_id: str
    trip_id: str
    story_group_id: str
    title: str
    content: str
    writing_style: StoryStyle
    daily_summaries: list[DailySummaryItem] = Field(default_factory=list)
    source_memory_ids: list[str] = Field(default_factory=list)
    instructions: str | None = None
    version: int
    status: StoryStatus
    is_selected: bool
    parent_story_id: str | None = None
    model: str
    created_at: datetime
    updated_at: datetime


class SocialPostItem(BaseModel):
    """Generated social media post with tone label."""

    tone: str = "travel"
    text: str = Field(..., min_length=1)


class TravelQuoteItem(BaseModel):
    """Generated travel quotation with theme category."""

    theme: str = "emotional_nostalgic"
    text: str = Field(..., min_length=1)


class CreativeKitGenerateRequest(BaseModel):
    """Request payload for generating grounded social posts, titles, and quotes."""

    writing_style: StoryStyle = StoryStyle.SIMPLE_PERSONAL_DIARY
    post_length: str = Field(default="short", pattern="^(short|long)$")
    instructions: str | None = Field(default=None, max_length=1000)

    @field_validator("instructions")
    @classmethod
    def clean_instructions(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class CreativeKitUpdateRequest(BaseModel):
    """Request payload for saving user edits to the trip's creative kit."""

    creative_titles: list[str] = Field(default_factory=list)
    instagram_posts: list[SocialPostItem] = Field(default_factory=list)
    facebook_posts: list[SocialPostItem] = Field(default_factory=list)
    short_captions: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    quotes: list[TravelQuoteItem] = Field(default_factory=list)
    closing_messages: list[str] = Field(default_factory=list)


class CreativeKitResponse(BaseModel):
    """Persisted creative kit for a trip (social posts, titles, quotes, closing messages)."""

    trip_id: str
    writing_style: str = "simple_personal_diary"
    post_length: str = "short"
    model: str = ""
    creative_titles: list[str] = Field(default_factory=list)
    instagram_posts: list[SocialPostItem] = Field(default_factory=list)
    facebook_posts: list[SocialPostItem] = Field(default_factory=list)
    short_captions: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    quotes: list[TravelQuoteItem] = Field(default_factory=list)
    closing_messages: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


SocialMediaTheme = Literal[
    "cinematic",
    "minimal",
    "adventure",
    "emotional",
    "luxury",
    "fun_casual",
]
SocialMediaPlatform = Literal["instagram", "facebook", "general"]


class PhotoSocialGenerateRequest(BaseModel):
    """Request payload for photo-based AI Social Media Studio generation."""

    memory_id: str = Field(..., min_length=1)
    theme: SocialMediaTheme = "cinematic"
    platform: SocialMediaPlatform = "instagram"


class PhotoSocialGenerateResponse(BaseModel):
    """Generated photo-specific social media content grounded in vision analysis."""

    trip_id: str
    memory_id: str
    theme: SocialMediaTheme
    platform: SocialMediaPlatform
    model: str = ""
    creative_titles: list[str] = Field(default_factory=list)
    captions: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)
    photo_description: str = ""
    photo_filename: str | None = None
    photo_date: str | None = None
    photo_location: str | None = None
    trip_title: str | None = None


class SocialPostSaveRequest(BaseModel):
    """Request payload to save a created/edited social media post."""

    memory_id: str = Field(..., min_length=1)
    theme: SocialMediaTheme = "cinematic"
    platform: SocialMediaPlatform = "instagram"
    creative_titles: list[str] = Field(default_factory=list)
    captions: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)
    photo_description: str = ""
    photo_filename: str | None = None
    photo_date: str | None = None
    photo_location: str | None = None
    trip_title: str | None = None
    model: str = ""


class SocialPostUpdateRequest(BaseModel):
    """Request payload to update an existing saved social media post."""

    theme: SocialMediaTheme | None = None
    platform: SocialMediaPlatform | None = None
    creative_titles: list[str] | None = None
    captions: list[str] | None = None
    hashtags: list[str] | None = None
    quotes: list[str] | None = None
    photo_description: str | None = None


class SocialPostResponse(BaseModel):
    """Saved photo-based social media post returned by the API."""

    id: str
    user_id: str
    trip_id: str
    memory_id: str
    theme: SocialMediaTheme
    platform: SocialMediaPlatform
    creative_titles: list[str] = Field(default_factory=list)
    captions: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)
    photo_description: str = ""
    photo_filename: str | None = None
    photo_date: str | None = None
    photo_location: str | None = None
    trip_title: str | None = None
    model: str = ""
    created_at: datetime
    updated_at: datetime
