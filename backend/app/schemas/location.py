"""Pydantic schemas for Interactive Travel Map and Location Management endpoints."""

import math
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.location import LocationSource, VerificationStatus
from app.models.memory import MemoryType


class LocationUpsertRequest(BaseModel):
    """Request payload for adding or updating a manual memory location."""

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    altitude: float | None = None
    location_name: str | None = Field(default=None, max_length=200)
    confirm: bool = True
    replace_verified_gps: bool = False

    @field_validator("latitude", "longitude")
    @classmethod
    def validate_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinate must be a finite number.")
        return round(float(value), 6)

    @field_validator("altitude")
    @classmethod
    def validate_altitude(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value):
            raise ValueError("Altitude must be a finite number.")
        return round(float(value), 2)

    @field_validator("location_name")
    @classmethod
    def clean_location_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class MemoryLocationResponse(BaseModel):
    """Effective location state for a trip memory."""

    id: str | None = None
    memory_id: str
    trip_id: str
    user_id: str
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None
    location_name: str | None = None
    location_source: LocationSource | None = None
    verification_status: VerificationStatus
    gps_status: Literal["valid", "missing", "invalid"]
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MapTripSummary(BaseModel):
    """Minimal trip metadata for map header rendering."""

    id: str
    title: str
    destination: str
    start_date: date
    end_date: date


class MapCenter(BaseModel):
    """Computed map center from available valid coordinates."""

    latitude: float
    longitude: float


class MapMarkerResponse(BaseModel):
    """Single geolocated memory marker for the interactive map."""

    memory_id: str
    memory_type: MemoryType
    latitude: float
    longitude: float
    altitude: float | None = None
    location_name: str | None = None
    location_source: LocationSource
    verification_status: VerificationStatus
    thumbnail_url: str | None = None
    capture_date: date
    caption: str | None = None
    scene_description: str | None = None
    activity_category: str
    original_filename: str | None = None
    title: str | None = None


class MapNearbyGroupResponse(BaseModel):
    """Cluster of geographically nearby memories without altering marker coordinates."""

    group_id: str
    center_latitude: float
    center_longitude: float
    memory_count: int
    memory_ids: list[str] = Field(default_factory=list)
    markers: list[MapMarkerResponse] = Field(default_factory=list)


class MapUnlocatedMemoryResponse(BaseModel):
    """Memory without valid GPS/manual coordinates (including AI-only suggestions)."""

    memory_id: str
    memory_type: MemoryType
    location_name: str | None = None
    location_source: LocationSource | None = None
    verification_status: VerificationStatus
    gps_status: Literal["missing", "invalid"]
    thumbnail_url: str | None = None
    capture_date: date
    caption: str | None = None
    scene_description: str | None = None
    activity_category: str
    original_filename: str | None = None
    title: str | None = None


class TripMapResponse(BaseModel):
    """Complete interactive map payload for a trip."""

    trip: MapTripSummary
    center: MapCenter | None = None
    markers: list[MapMarkerResponse] = Field(default_factory=list)
    nearby_groups: list[MapNearbyGroupResponse] = Field(default_factory=list)
    unlocated_memories: list[MapUnlocatedMemoryResponse] = Field(default_factory=list)
    total_markers: int = 0
    total_unlocated: int = 0
