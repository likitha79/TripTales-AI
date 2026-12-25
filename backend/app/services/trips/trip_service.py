"""Business logic for Travel Management (CRUD and ownership enforcement)."""

import shutil
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.trip import TripDocument
from app.schemas.trip import TripCreateRequest, TripResponse, TripUpdateRequest
from app.services.embeddings.faiss_store import FaissVectorStore
from app.services.trips.trip_repository import TripRepository

_TRIP_CHILD_COLLECTIONS: tuple[str, ...] = (
    "memories",
    "image_analyses",
    "trip_organizations",
    "trip_highlights",
    "memory_locations",
    "travel_stories",
    "travel_journals",
    "memory_embeddings",
    "trip_person_groups",
    "trip_face_records",
)


def _to_trip_response(trip: TripDocument) -> TripResponse:
    """Map an internal TripDocument to a public TripResponse."""
    if trip.id is None:
        raise ValueError("Trip document is missing an ID.")
    return TripResponse(
        id=trip.id,
        user_id=trip.user_id,
        title=trip.title,
        destination=trip.destination,
        start_date=trip.start_date,
        end_date=trip.end_date,
        description=trip.description,
        created_at=trip.created_at,
        updated_at=trip.updated_at,
    )


def _validate_object_id(value: str, label: str = "trip ID") -> None:
    """Reject malformed MongoDB ObjectId strings with HTTP 400."""
    if not ObjectId.is_valid(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label} format.",
        )


class TripService:
    """Handles trip CRUD operations with strict per-user ownership checks."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        settings: Settings | None = None,
        vector_store: FaissVectorStore | None = None,
    ) -> None:
        self.database = database
        self.settings = settings
        self.vector_store = vector_store

    def _get_repository(self) -> TripRepository:
        """Return a TripRepository backed by the shared MongoDB database."""
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return TripRepository(self.database)

    def _get_owned_trip(
        self,
        repo: TripRepository,
        trip_id: str,
        user_id: str,
    ) -> TripDocument:
        """Fetch a trip and verify it exists and belongs to the authenticated user."""
        _validate_object_id(trip_id, "trip ID")
        trip = repo.find_by_id(trip_id)
        if trip is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Trip not found.",
            )
        if trip.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this trip.",
            )
        return trip

    def create_trip(self, payload: TripCreateRequest, user_id: str) -> TripResponse:
        """Create a new trip associated with the authenticated user."""
        repo = self._get_repository()
        _validate_object_id(user_id, "user ID")
        now = datetime.now(timezone.utc)
        trip_doc = TripDocument(
            user_id=user_id,
            title=payload.title,
            destination=payload.destination,
            start_date=payload.start_date,
            end_date=payload.end_date,
            description=payload.description,
            created_at=now,
            updated_at=now,
        )
        created = repo.create(trip_doc)
        return _to_trip_response(created)

    def list_trips(self, user_id: str) -> list[TripResponse]:
        """List all trips owned by the authenticated user, newest start_date first."""
        repo = self._get_repository()
        _validate_object_id(user_id, "user ID")
        trips = repo.list_by_user(user_id)
        return [_to_trip_response(trip) for trip in trips]

    def get_trip(self, trip_id: str, user_id: str) -> TripResponse:
        """Retrieve a single trip owned by the authenticated user."""
        repo = self._get_repository()
        trip = self._get_owned_trip(repo, trip_id, user_id)
        return _to_trip_response(trip)

    def update_trip(
        self,
        trip_id: str,
        payload: TripUpdateRequest,
        user_id: str,
    ) -> TripResponse:
        """Update an existing trip owned by the authenticated user."""
        repo = self._get_repository()
        existing = self._get_owned_trip(repo, trip_id, user_id)

        fields_to_update = payload.model_fields_set
        if not fields_to_update:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one field must be provided for update.",
            )

        effective_start = payload.start_date if "start_date" in fields_to_update else existing.start_date
        effective_end = payload.end_date if "end_date" in fields_to_update else existing.end_date
        if effective_start is not None and effective_end is not None and effective_end < effective_start:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="end_date cannot be earlier than start_date.",
            )

        updates: dict[str, Any] = {}
        for field_name in fields_to_update:
            value = getattr(payload, field_name)
            if field_name in {"start_date", "end_date"}:
                updates[field_name] = value.isoformat()
            else:
                updates[field_name] = value
        updates["updated_at"] = datetime.now(timezone.utc)

        updated = repo.update_by_id(trip_id, user_id, updates)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Trip not found.",
            )
        return _to_trip_response(updated)

    def delete_trip(self, trip_id: str, user_id: str) -> None:
        """Delete an owned trip and cascade-clean child records and local upload directory."""
        repo = self._get_repository()
        self._get_owned_trip(repo, trip_id, user_id)
        deleted = repo.delete_by_id(trip_id, user_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Trip not found.",
            )

        assert self.database is not None
        trip_oid = ObjectId(trip_id)
        user_oid = ObjectId(user_id)
        for col_name in _TRIP_CHILD_COLLECTIONS:
            try:
                collection = self.database[col_name]
            except KeyError:
                continue
            delete_many = getattr(collection, "delete_many", None)
            if callable(delete_many):
                delete_many({"trip_id": trip_oid, "user_id": user_oid})

        if self.vector_store is not None:
            self.vector_store.remove_trip_vectors(user_id=user_id, trip_id=trip_id)

        if self.settings is not None:
            upload_root = self.settings.upload_root_path
            trip_dir = (upload_root / user_id / trip_id).resolve()
            if upload_root in trip_dir.parents and trip_dir.exists() and trip_dir.is_dir():
                shutil.rmtree(trip_dir, ignore_errors=True)
            faces_dir = (upload_root / "_faces" / user_id / trip_id).resolve()
            if upload_root in faces_dir.parents and faces_dir.exists() and faces_dir.is_dir():
                shutil.rmtree(faces_dir, ignore_errors=True)
