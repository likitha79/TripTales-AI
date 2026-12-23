"""Root API route."""

from fastapi import APIRouter, Depends

from app.controllers.health_controller import get_root_info
from app.core.config import Settings, get_settings
from app.schemas.health import RootResponse

router = APIRouter(tags=["General"])


@router.get("/", response_model=RootResponse, summary="API root endpoint")
async def read_root(settings: Settings = Depends(get_settings)) -> RootResponse:
    """Return basic information about the TripTales AI API."""
    return get_root_info(settings)
