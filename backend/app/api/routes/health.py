"""Health check API route."""

from fastapi import APIRouter, Depends

from app.controllers.health_controller import get_health_status
from app.core.config import Settings, get_settings
from app.database.mongodb import mongodb_manager
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Health check endpoint")
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return the current health status of the backend service."""
    return get_health_status(settings, mongodb_manager)
