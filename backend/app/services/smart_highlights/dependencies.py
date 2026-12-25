"""Reusable FastAPI dependencies for Smart Memory Highlights."""

from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.smart_highlights.highlight_service import HighlightService
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService


def get_highlight_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
) -> HighlightService:
    """Provide a HighlightService bound to MongoDB, TripService, and Settings."""
    return HighlightService(database=database, trip_service=trip_service, settings=settings)
