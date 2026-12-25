"""Main entry point for the TripTales AI FastAPI backend."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import PyMongoError

from app.api import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.database.mongodb import mongodb_manager
from app.services.auth.refresh_session_repository import ensure_refresh_session_indexes
from app.services.auth.user_repository import ensure_user_indexes
from app.services.computer_vision.analysis_repository import ensure_image_analysis_indexes
from app.services.embeddings.embedding_repository import ensure_embedding_indexes
from app.services.journal.journal_repository import ensure_journal_indexes
from app.services.media.memory_repository import ensure_memory_indexes
from app.services.organization.organization_repository import ensure_organization_indexes
from app.services.people.people_repository import ensure_people_indexes
from app.services.smart_highlights.highlight_repository import ensure_highlight_indexes
from app.services.storytelling.social_post_repository import ensure_social_post_indexes
from app.services.storytelling.story_repository import ensure_story_indexes
from app.services.travel_map.location_repository import ensure_location_indexes
from app.services.trips.trip_repository import ensure_trip_indexes
from app.utils.metrics import prometheus_http_middleware
from app.utils.observability import langfuse_manager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown lifecycle."""
    settings = get_settings()
    langfuse_manager.initialize(settings)
    connected = mongodb_manager.connect(settings)
    if connected:
        database = mongodb_manager.get_database()
        if database is not None:
            try:
                ensure_user_indexes(database)
                ensure_refresh_session_indexes(database)
                ensure_trip_indexes(database)
                ensure_memory_indexes(database)
                ensure_image_analysis_indexes(database)
                ensure_organization_indexes(database)
                ensure_highlight_indexes(database)
                ensure_location_indexes(database)
                ensure_story_indexes(database)
                ensure_social_post_indexes(database)
                ensure_journal_indexes(database)
                ensure_embedding_indexes(database)
                try:
                    ensure_people_indexes(database)
                except KeyError:
                    pass
            except PyMongoError as exc:
                logger.warning("Failed to ensure database indexes (%s).", type(exc).__name__)
    yield
    langfuse_manager.shutdown()
    mongodb_manager.close()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Backend API foundation for TripTales AI.",
        debug=settings.debug,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.middleware("http")(prometheus_http_middleware)

    register_exception_handlers(application)
    application.include_router(api_router)

    return application


app = create_app()


if __name__ == "__main__":
    current_settings = get_settings()
    uvicorn.run(
        "main:app",
        host=current_settings.host,
        port=current_settings.port,
        reload=current_settings.debug,
    )
