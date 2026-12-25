"""Reusable FastAPI dependencies for Intelligent Travel Memory Organization."""

from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.organization.organization_service import OrganizationService
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService


def get_organization_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
) -> OrganizationService:
    """Provide an OrganizationService bound to MongoDB, TripService, and Settings."""
    return OrganizationService(database=database, trip_service=trip_service, settings=settings)
