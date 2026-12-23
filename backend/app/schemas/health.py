"""Pydantic response schemas for root and health endpoints."""

from pydantic import BaseModel


class RootResponse(BaseModel):
    """Response payload for the API root endpoint."""

    name: str
    version: str
    status: str
    docs_url: str


class HealthResponse(BaseModel):
    """Response payload for the API health check endpoint."""

    status: str
    service: str
    version: str
    environment: str
    database: str
