"""Root API route."""

from fastapi import APIRouter, Depends, Response

from app.controllers.health_controller import get_root_info
from app.core.config import Settings, get_settings
from app.schemas.health import RootResponse
from app.utils.metrics import render_prometheus_metrics

router = APIRouter(tags=["General"])


@router.get("/", response_model=RootResponse, summary="API root endpoint")
async def read_root(settings: Settings = Depends(get_settings)) -> RootResponse:
    """Return basic information about the TripTales AI API."""
    return get_root_info(settings)


@router.get("/metrics", summary="Prometheus metrics endpoint")
async def get_prometheus_metrics() -> Response:
    """Expose Prometheus-compatible application metrics."""
    return render_prometheus_metrics()
