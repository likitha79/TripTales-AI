"""API router registration."""

from fastapi import APIRouter

from app.api.routes import (
    auth,
    embeddings,
    health,
    highlights,
    journals,
    map as travel_map,
    memories,
    memory_analysis,
    organization,
    people,
    root,
    stories,
    trips,
)

api_router = APIRouter()
api_router.include_router(root.router)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(trips.router)
api_router.include_router(memories.router)
api_router.include_router(memory_analysis.router)
api_router.include_router(organization.router)
api_router.include_router(people.router)
api_router.include_router(highlights.router)
api_router.include_router(travel_map.router)
api_router.include_router(stories.router)
api_router.include_router(journals.router)
api_router.include_router(embeddings.router)

__all__ = ["api_router"]
