"""FastAPI dependency providers for People Albums."""

from functools import lru_cache
from typing import Any

from fastapi import Depends
from pymongo.database import Database

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database
from app.services.people.face_engine import InsightFaceEngine
from app.services.people.people_service import PeopleService
from app.services.trips.dependencies import get_trip_service
from app.services.trips.trip_service import TripService


@lru_cache
def _get_shared_face_engine(
    model_name: str,
    min_det_score: float,
    min_size_px: int,
) -> InsightFaceEngine:
    return InsightFaceEngine(
        model_name=model_name,
        min_det_score=min_det_score,
        min_size_px=min_size_px,
    )


def get_people_service(
    database: Database[dict[str, Any]] | None = Depends(get_database),
    trip_service: TripService = Depends(get_trip_service),
    settings: Settings = Depends(get_settings),
) -> PeopleService:
    """Provide a PeopleService instance using the shared local InsightFace engine."""
    engine = _get_shared_face_engine(
        settings.people_face_model_name,
        settings.people_face_det_score_min,
        settings.people_face_min_size_px,
    )
    return PeopleService(
        database=database,
        trip_service=trip_service,
        settings=settings,
        face_engine=engine,
    )
