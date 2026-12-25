"""Controller functions for root and health endpoints."""

from app.core.config import Settings
from app.database.mongodb import MongoDBManager
from app.schemas.health import HealthResponse, RootResponse


def get_root_info(settings: Settings) -> RootResponse:
    """Build basic API metadata returned at the root endpoint."""
    return RootResponse(
        name=settings.app_name,
        version=settings.app_version,
        status="running",
        docs_url="/docs",
    )


def get_health_status(settings: Settings, db_manager: MongoDBManager) -> HealthResponse:
    """Build the service health payload with the live MongoDB status."""
    db_status = db_manager.get_status()
    service_status = "degraded" if db_status == "disconnected" else "ok"
    return HealthResponse(
        status=service_status,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database=db_status,
    )
