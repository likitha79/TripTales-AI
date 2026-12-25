"""Reusable FastAPI dependencies for Digital Travel Journal and Export."""

from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.journal.journal_service import JournalService
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService


def get_journal_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
) -> JournalService:
    """Provide a JournalService bound to MongoDB, TripService, and Settings."""
    return JournalService(database=database, trip_service=trip_service, settings=settings)
