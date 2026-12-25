"""Reusable FastAPI dependencies for Generative AI Travel Storytelling."""

from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.computer_vision.dependencies import get_computer_vision_service
from app.services.computer_vision.vision_service import ComputerVisionService
from app.services.embeddings.dependencies import get_embedding_service
from app.services.embeddings.embedding_service import EmbeddingService
from app.services.storytelling.groq_story_client import GroqStoryClient
from app.services.storytelling.story_service import StorytellingService
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService


def get_groq_story_client() -> GroqStoryClient:
    """Provide a GroqStoryClient instance."""
    return GroqStoryClient()


def get_storytelling_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
    story_client: GroqStoryClient = Depends(get_groq_story_client),
    embedding_service: EmbeddingService | None = Depends(get_embedding_service),
    vision_service: ComputerVisionService = Depends(get_computer_vision_service),
) -> StorytellingService:
    """Provide a StorytellingService bound to MongoDB, TripService, Vision, and Groq."""
    return StorytellingService(
        database=database,
        trip_service=trip_service,
        settings=settings,
        story_client=story_client,
        embedding_service=embedding_service,
        vision_service=vision_service,
    )
