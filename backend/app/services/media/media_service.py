"""Business logic for multimodal memory uploads (photos, videos, notes)."""

import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile, status
from pymongo.database import Database

logger = logging.getLogger(__name__)

from app.core.config import Settings
from app.models.memory import MemoryDocument, MemoryType
from app.schemas.memory import MemoryNoteUpdateRequest, MemoryResponse, NoteCreateRequest
from app.schemas.trip import TripResponse
from app.services.embeddings.faiss_store import FaissVectorStore
from app.services.media.cloudinary_storage import (
    CloudinaryStorageError,
    delete_from_cloudinary,
    upload_to_cloudinary,
)
from app.services.media.memory_repository import MemoryRepository
from app.services.media.storage import (
    generate_safe_filename,
    get_validated_extension,
    remove_dir_quietly,
    remove_file_quietly,
    resolve_safe_path,
    sanitize_original_filename,
    save_upload_file_with_limit,
    validate_content_type,
)
from app.services.metadata.image_metadata import extract_image_metadata
from app.services.metadata.video_metadata import extract_video_metadata_and_frames
from app.services.trips.trip_service import TripService

ALLOWED_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_PHOTO_MIME_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
EXTENSION_TO_PILLOW_FORMAT = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov"}
ALLOWED_VIDEO_MIME_TYPES = {"video/mp4", "video/quicktime"}


def _to_memory_response(memory: MemoryDocument) -> MemoryResponse:
    """Map an internal MemoryDocument to a public MemoryResponse."""
    if memory.id is None:
        raise ValueError("Memory document is missing an ID.")
    return MemoryResponse(
        id=memory.id,
        trip_id=memory.trip_id,
        user_id=memory.user_id,
        memory_type=memory.memory_type,
        original_filename=memory.original_filename,
        content_type=memory.content_type,
        file_size_bytes=memory.file_size_bytes,
        storage_path=memory.storage_path,
        cloudinary_url=memory.cloudinary_url,
        cloudinary_public_id=memory.cloudinary_public_id,
        storage_provider=memory.storage_provider,
        title=memory.title,
        note_text=memory.note_text,
        caption=memory.caption,
        trip_day_number=memory.trip_day_number,
        trip_day_date=memory.trip_day_date,
        metadata=memory.metadata,
        created_at=memory.created_at,
        updated_at=memory.updated_at,
    )


class MediaService:
    """Coordinates file validation, safe storage, metadata extraction, and persistence."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        trip_service: TripService,
        settings: Settings,
        vector_store: FaissVectorStore | None = None,
        embedding_service: Any | None = None,
    ) -> None:
        self.database = database
        self.trip_service = trip_service
        self.settings = settings
        self.vector_store = vector_store
        self.embedding_service = embedding_service

    def _get_repository(self) -> MemoryRepository:
        """Return a MemoryRepository backed by the shared MongoDB database."""
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return MemoryRepository(self.database)

    def _verify_trip_ownership(self, trip_id: str, user_id: str) -> TripResponse:
        """Reuse TripService to verify ObjectId validity, existence, and ownership."""
        return self.trip_service.get_trip(trip_id, user_id)

    def _resolve_and_validate_trip_day(
        self,
        trip: TripResponse,
        trip_day_number: int | None,
        trip_day_date: date | None,
    ) -> tuple[int | None, date | None]:
        """Validate optional trip day selection against the trip's start_date..end_date."""
        if trip_day_number is None and trip_day_date is None:
            return None, None

        total_days = (trip.end_date - trip.start_date).days + 1
        if trip_day_number is not None:
            if trip_day_number < 1 or trip_day_number > total_days:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Selected trip day must be between 1 and {total_days} for this trip.",
                )
            expected_date = trip.start_date + timedelta(days=trip_day_number - 1)
            if trip_day_date is not None and trip_day_date != expected_date:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Selected trip_day_date ({trip_day_date.isoformat()}) does not match "
                        f"Day {trip_day_number} ({expected_date.isoformat()})."
                    ),
                )
            return trip_day_number, expected_date

        assert trip_day_date is not None
        if trip_day_date < trip.start_date or trip_day_date > trip.end_date:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Selected trip_day_date must be between "
                    f"{trip.start_date.isoformat()} and {trip.end_date.isoformat()}."
                ),
            )
        computed_day = (trip_day_date - trip.start_date).days + 1
        return computed_day, trip_day_date

    def _relative_storage_path(self, full_path: Path) -> str:
        """Return a forward-slash path relative to the configured upload root."""
        return full_path.resolve().relative_to(self.settings.upload_root_path).as_posix()

    def upload_photos(
        self,
        trip_id: str,
        user_id: str,
        files: list[UploadFile],
        trip_day_number: int | None = None,
        trip_day_date: date | None = None,
        captions: list[str] | None = None,
    ) -> list[MemoryResponse]:
        """Validate, store, extract EXIF metadata, and persist one or more photos."""
        trip = self._verify_trip_ownership(trip_id, user_id)
        resolved_day, resolved_date = self._resolve_and_validate_trip_day(
            trip, trip_day_number, trip_day_date
        )
        repo = self._get_repository()

        if not files:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one photo file must be provided.",
            )
        if len(files) > self.settings.max_photos_per_upload:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot upload more than {self.settings.max_photos_per_upload} photos per request.",
            )

        cleaned_captions: list[str | None]
        if captions is not None:
            if len(captions) != len(files):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Each uploaded photo must have a corresponding caption.",
                )
            cleaned_captions = []
            for cap in captions:
                cleaned = cap.strip()
                if not cleaned:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Caption cannot be blank for uploaded photos.",
                    )
                cleaned_captions.append(cleaned)
        elif resolved_day is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Caption is required for each uploaded photo.",
            )
        else:
            cleaned_captions = [None] * len(files)

        # Validate metadata headers for every file before saving anything to disk.
        validated_files: list[tuple[UploadFile, str, str]] = []
        for upload in files:
            ext = get_validated_extension(upload.filename, ALLOWED_PHOTO_EXTENSIONS)
            mime = validate_content_type(upload.content_type, ALLOWED_PHOTO_MIME_TYPES)
            validated_files.append((upload, ext, mime))

        saved_paths: list[Path] = []
        uploaded_cloudinary_ids: list[str] = []
        prepared_docs: list[MemoryDocument] = []
        inserted_ids: list[str] = []
        upload_root = self.settings.upload_root_path
        use_cloudinary = self.settings.cloudinary_enabled

        try:
            # Phase 1: store, verify image content, and extract metadata for all files.
            for idx, (upload, ext, mime) in enumerate(validated_files):
                safe_name = generate_safe_filename(ext)
                dest_path = resolve_safe_path(
                    upload_root, "users", user_id, "trips", trip_id, "photos", safe_name
                )
                file_size = save_upload_file_with_limit(
                    upload,
                    dest_path,
                    self.settings.max_photo_size_bytes,
                )
                saved_paths.append(dest_path)

                try:
                    image_metadata = extract_image_metadata(dest_path)
                except ValueError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=str(exc),
                    ) from exc

                expected_format = EXTENSION_TO_PILLOW_FORMAT[ext]
                if image_metadata.get("format") != expected_format:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Uploaded image content does not match its file extension.",
                    )

                storage_path: str | None = self._relative_storage_path(dest_path)
                cloudinary_url: str | None = None
                cloudinary_public_id: str | None = None
                storage_provider = "local"

                if use_cloudinary:
                    try:
                        cloud_res = upload_to_cloudinary(
                            dest_path,
                            self.settings,
                            subfolder=f"users/{user_id}/trips/{trip_id}/photos",
                            resource_type="image",
                        )
                    except CloudinaryStorageError as exc:
                        raise HTTPException(
                            status_code=status.HTTP_502_BAD_GATEWAY,
                            detail=str(exc),
                        ) from exc
                    uploaded_cloudinary_ids.append(cloud_res.public_id)
                    cloudinary_url = cloud_res.secure_url
                    cloudinary_public_id = cloud_res.public_id
                    storage_provider = "cloudinary"
                    storage_path = None
                    remove_file_quietly(dest_path)

                now = datetime.now(timezone.utc)
                prepared_docs.append(
                    MemoryDocument(
                        trip_id=trip_id,
                        user_id=user_id,
                        memory_type=MemoryType.PHOTO,
                        original_filename=sanitize_original_filename(upload.filename),
                        content_type=mime,
                        file_size_bytes=file_size,
                        storage_path=storage_path,
                        cloudinary_url=cloudinary_url,
                        cloudinary_public_id=cloudinary_public_id,
                        storage_provider=storage_provider,
                        caption=cleaned_captions[idx],
                        trip_day_number=resolved_day,
                        trip_day_date=resolved_date,
                        metadata=image_metadata,
                        created_at=now,
                        updated_at=now,
                    )
                )

            # Phase 2: persist all validated records only after every file succeeds.
            created_memories: list[MemoryResponse] = []
            for doc in prepared_docs:
                created = repo.create(doc)
                if created.id is not None:
                    inserted_ids.append(created.id)
                created_memories.append(_to_memory_response(created))
            self._mark_trip_summaries_stale(trip_id, user_id, target_date=resolved_date)
            if not self.settings.auto_index_on_upload:
                logger.info(
                    "Skipping automatic embedding indexing for %d uploaded photo(s) in trip %s (AUTO_INDEX_ON_UPLOAD=false).",
                    len(inserted_ids),
                    trip_id,
                )
            elif self.embedding_service is not None:
                for mid in inserted_ids:
                    self.embedding_service.sync_single_memory_safely(trip_id, mid, user_id)
        except Exception:
            for memory_id in inserted_ids:
                try:
                    repo.delete_by_id(memory_id)
                except Exception:
                    pass
            for public_id in uploaded_cloudinary_ids:
                delete_from_cloudinary(public_id, self.settings, resource_type="image")
            for path in saved_paths:
                remove_file_quietly(path)
            raise

        return created_memories

    def upload_video(
        self,
        trip_id: str,
        user_id: str,
        file: UploadFile,
        trip_day_number: int | None = None,
        trip_day_date: date | None = None,
        caption: str | None = None,
    ) -> MemoryResponse:
        """Validate, store, extract frames/metadata with OpenCV, and persist a video."""
        trip = self._verify_trip_ownership(trip_id, user_id)
        resolved_day, resolved_date = self._resolve_and_validate_trip_day(
            trip, trip_day_number, trip_day_date
        )
        cleaned_caption: str | None = None
        if caption is not None:
            cleaned_caption = caption.strip()
            if not cleaned_caption:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Caption cannot be blank for uploaded videos.",
                )
        elif resolved_day is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Caption is required when uploading a video.",
            )
        repo = self._get_repository()

        ext = get_validated_extension(file.filename, ALLOWED_VIDEO_EXTENSIONS)
        mime = validate_content_type(file.content_type, ALLOWED_VIDEO_MIME_TYPES)

        safe_name = generate_safe_filename(ext)
        video_stem = Path(safe_name).stem
        upload_root = self.settings.upload_root_path

        dest_path = resolve_safe_path(
            upload_root, "users", user_id, "trips", trip_id, "videos", safe_name
        )
        frames_dir = resolve_safe_path(
            upload_root, "users", user_id, "trips", trip_id, "frames", video_stem
        )

        file_size = save_upload_file_with_limit(
            file,
            dest_path,
            self.settings.max_video_size_bytes,
        )

        uploaded_cloudinary_id: str | None = None
        try:
            try:
                video_metadata = extract_video_metadata_and_frames(
                    video_path=dest_path,
                    frames_dir=frames_dir,
                    upload_root=upload_root,
                    max_frames=self.settings.video_max_frames,
                )
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=str(exc),
                ) from exc

            storage_path: str | None = self._relative_storage_path(dest_path)
            cloudinary_url: str | None = None
            cloudinary_public_id: str | None = None
            storage_provider = "local"

            if self.settings.cloudinary_enabled:
                try:
                    cloud_res = upload_to_cloudinary(
                        dest_path,
                        self.settings,
                        subfolder=f"users/{user_id}/trips/{trip_id}/videos",
                        resource_type="video",
                    )
                except CloudinaryStorageError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail=str(exc),
                    ) from exc
                uploaded_cloudinary_id = cloud_res.public_id
                cloudinary_url = cloud_res.secure_url
                cloudinary_public_id = cloud_res.public_id
                storage_provider = "cloudinary"
                storage_path = None
                remove_file_quietly(dest_path)

            now = datetime.now(timezone.utc)
            memory_doc = MemoryDocument(
                trip_id=trip_id,
                user_id=user_id,
                memory_type=MemoryType.VIDEO,
                original_filename=sanitize_original_filename(file.filename),
                content_type=mime,
                file_size_bytes=file_size,
                storage_path=storage_path,
                cloudinary_url=cloudinary_url,
                cloudinary_public_id=cloudinary_public_id,
                storage_provider=storage_provider,
                caption=cleaned_caption,
                trip_day_number=resolved_day,
                trip_day_date=resolved_date,
                metadata=video_metadata,
                created_at=now,
                updated_at=now,
            )
            created = repo.create(memory_doc)
            self._mark_trip_summaries_stale(trip_id, user_id, target_date=resolved_date)
            if not self.settings.auto_index_on_upload:
                logger.info(
                    "Skipping automatic embedding indexing for uploaded video in trip %s (AUTO_INDEX_ON_UPLOAD=false).",
                    trip_id,
                )
            elif self.embedding_service is not None and created.id is not None:
                self.embedding_service.sync_single_memory_safely(trip_id, created.id, user_id)
            return _to_memory_response(created)
        except Exception:
            if uploaded_cloudinary_id:
                delete_from_cloudinary(
                    uploaded_cloudinary_id, self.settings, resource_type="video"
                )
            remove_file_quietly(dest_path)
            remove_dir_quietly(frames_dir)
            raise

    def create_note(
        self,
        trip_id: str,
        user_id: str,
        payload: NoteCreateRequest,
    ) -> MemoryResponse:
        """Create a standalone travel note or attach a note to an existing photo/video."""
        trip = self._verify_trip_ownership(trip_id, user_id)
        repo = self._get_repository()

        if payload.target_memory_id is not None:
            from bson import ObjectId

            if not ObjectId.is_valid(payload.target_memory_id):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid target memory ID format.",
                )
            target = repo.find_by_id(payload.target_memory_id)
            if target is None or target.trip_id != trip_id or target.user_id != user_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target media memory not found for this trip.",
                )
            if target.memory_type not in (MemoryType.PHOTO, MemoryType.VIDEO):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Notes can only be attached to photo or video memories.",
                )
            updated = repo.update_note(
                memory_id=payload.target_memory_id,
                trip_id=trip_id,
                user_id=user_id,
                note_text=payload.content,
                title=payload.title,
                update_title=payload.title is not None,
            )
            if updated is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target media memory not found for this trip.",
                )
            self._mark_trip_summaries_stale(trip_id, user_id, target_date=updated.trip_day_date)
            return _to_memory_response(updated)

        resolved_day, resolved_date = self._resolve_and_validate_trip_day(
            trip, payload.trip_day_number, payload.trip_day_date
        )

        now = datetime.now(timezone.utc)
        memory_doc = MemoryDocument(
            trip_id=trip_id,
            user_id=user_id,
            memory_type=MemoryType.NOTE,
            title=payload.title,
            note_text=payload.content,
            trip_day_number=resolved_day,
            trip_day_date=resolved_date,
            metadata={"character_count": len(payload.content)},
            created_at=now,
            updated_at=now,
        )
        created = repo.create(memory_doc)
        if not self.settings.auto_index_on_upload:
            logger.info(
                "Skipping automatic embedding indexing for created note in trip %s (AUTO_INDEX_ON_UPLOAD=false).",
                trip_id,
            )
        elif self.embedding_service is not None and created.id is not None:
            self.embedding_service.sync_single_memory_safely(trip_id, created.id, user_id)
        return _to_memory_response(created)

    def update_memory_note(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
        payload: MemoryNoteUpdateRequest,
    ) -> MemoryResponse:
        """Add, edit, or clear the personal note attached to an owned memory."""
        from bson import ObjectId

        self._verify_trip_ownership(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        repo = self._get_repository()
        existing = repo.find_by_id(memory_id)
        if existing is None or existing.trip_id != trip_id or existing.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found for this trip.",
            )
        updated = repo.update_note(
            memory_id=memory_id,
            trip_id=trip_id,
            user_id=user_id,
            note_text=payload.note_text,
            title=payload.title,
            update_title="title" in payload.model_fields_set,
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found for this trip.",
            )
        self._mark_trip_summaries_stale(
            trip_id,
            user_id,
            target_date=updated.trip_day_date,
        )
        if not self.settings.auto_index_on_upload:
            logger.info(
                "Skipping automatic embedding indexing for updated note on memory %s (AUTO_INDEX_ON_UPLOAD=false).",
                memory_id,
            )
        elif self.embedding_service is not None:
            self.embedding_service.sync_single_memory_safely(trip_id, memory_id, user_id)
        return _to_memory_response(updated)

    def _mark_trip_summaries_stale(
        self,
        trip_id: str,
        user_id: str,
        target_date: date | None = None,
    ) -> None:
        """Mark persisted day summaries in `trip_organizations` as outdated after memory changes."""
        if self.database is None:
            return
        from bson import ObjectId

        if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(user_id):
            return
        try:
            col = self.database["trip_organizations"]
        except KeyError:
            return
        query = {"trip_id": ObjectId(trip_id), "user_id": ObjectId(user_id)}
        doc = col.find_one(query)
        if not doc:
            return
        summaries = list(doc.get("daily_summaries") or [])
        if not summaries:
            return
        target_iso = target_date.isoformat() if target_date is not None else None
        changed = False
        for item in summaries:
            if not isinstance(item, dict):
                continue
            if target_iso is None or item.get("travel_date") == target_iso:
                if not item.get("is_stale"):
                    item["is_stale"] = True
                    changed = True
        if changed:
            col.find_one_and_update(
                query,
                {"$set": {"daily_summaries": summaries, "updated_at": datetime.now(timezone.utc)}},
            )

    def delete_memory(self, trip_id: str, memory_id: str, user_id: str) -> None:
        """Delete an owned memory and clean up its files, child records, and FAISS vector."""
        from bson import ObjectId

        self._verify_trip_ownership(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        repo = self._get_repository()
        memory = repo.find_by_id(memory_id)
        if memory is None or memory.trip_id != trip_id or memory.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found for this trip.",
            )

        deleted = repo.delete_by_id(memory_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found for this trip.",
            )

        if memory.cloudinary_public_id:
            res_type = "video" if memory.memory_type == MemoryType.VIDEO else "image"
            delete_from_cloudinary(
                memory.cloudinary_public_id,
                self.settings,
                resource_type=res_type,
            )

        upload_root = self.settings.upload_root_path
        if memory.storage_path:
            parts = [part for part in Path(memory.storage_path).parts if part not in ("", ".")]
            if parts:
                try:
                    file_path = resolve_safe_path(upload_root, *parts)
                    remove_file_quietly(file_path)
                except HTTPException:
                    pass

        frames = memory.metadata.get("frames")
        if isinstance(frames, list):
            for frame in frames:
                if isinstance(frame, dict) and isinstance(frame.get("storage_path"), str):
                    f_parts = [
                        part for part in Path(frame["storage_path"]).parts if part not in ("", ".")
                    ]
                    if f_parts:
                        try:
                            frame_path = resolve_safe_path(upload_root, *f_parts)
                            remove_file_quietly(frame_path)
                            parent_dir = frame_path.parent
                            if (
                                upload_root in parent_dir.parents
                                and parent_dir.exists()
                                and not any(parent_dir.iterdir())
                            ):
                                remove_dir_quietly(parent_dir)
                        except HTTPException:
                            pass

        assert self.database is not None
        mem_oid = ObjectId(memory_id)
        trip_oid = ObjectId(trip_id)
        user_oid = ObjectId(user_id)

        # Remove FAISS vector(s) before deleting embedding metadata
        try:
            emb_col = self.database["memory_embeddings"]
            emb_cursor = emb_col.find(
                {"memory_id": mem_oid, "trip_id": trip_oid, "user_id": user_oid}
            )
            vector_ids = [
                int(doc["vector_id"])
                for doc in emb_cursor
                if isinstance(doc.get("vector_id"), int)
            ]
            if vector_ids and self.vector_store is not None:
                self.vector_store.remove_vector_ids(vector_ids)
        except KeyError:
            pass

        for col_name in (
            "image_analyses",
            "memory_locations",
            "trip_highlights",
            "memory_embeddings",
        ):
            try:
                collection = self.database[col_name]
            except KeyError:
                continue
            delete_many = getattr(collection, "delete_many", None)
            if callable(delete_many):
                delete_many({"memory_id": mem_oid, "trip_id": trip_oid, "user_id": user_oid})

        # Clean up People Albums face records & recalculate affected person groups
        try:
            from app.services.people.people_repository import PeopleRepository

            people_repo = PeopleRepository(self.database)
            removed_faces = people_repo.delete_faces_for_memory(trip_id, memory_id, user_id)
            if removed_faces:
                for face in removed_faces:
                    if face.crop_storage_path:
                        f_parts = [p for p in Path(face.crop_storage_path).parts if p not in ("", ".")]
                        if f_parts:
                            try:
                                remove_file_quietly(resolve_safe_path(upload_root, *f_parts))
                            except HTTPException:
                                pass
                # Recalculate remaining group counts and representative faces
                grouped_faces = people_repo.list_faces(trip_id, user_id)
                by_gid: dict[str, list[Any]] = {}
                for gf in grouped_faces:
                    if gf.group_id and gf.status.value == "grouped":
                        by_gid.setdefault(gf.group_id, []).append(gf)
                for grp in people_repo.list_groups(trip_id, user_id):
                    if grp.id is None:
                        continue
                    g_faces = by_gid.get(grp.id, [])
                    if not g_faces:
                        people_repo.delete_group(trip_id, grp.id, user_id)
                    else:
                        rep_id = grp.representative_face_id
                        if not rep_id or not any(f.id == rep_id for f in g_faces):
                            rep_id = max(g_faces, key=lambda f: f.det_score).id
                        people_repo.update_group(
                            trip_id,
                            grp.id,
                            user_id,
                            {
                                "photo_count": len({f.memory_id for f in g_faces}),
                                "face_count": len(g_faces),
                                "representative_face_id": ObjectId(rep_id) if rep_id else None,
                            },
                        )
        except Exception as exc:
            logger.warning("People cleanup on memory delete failed: %s", exc, exc_info=True)

        self._mark_trip_summaries_stale(
            trip_id,
            user_id,
            target_date=memory.trip_day_date,
        )

    def list_memories(
        self,
        trip_id: str,
        user_id: str,
        memory_type: MemoryType | None = None,
    ) -> list[MemoryResponse]:
        """List memories for an owned trip, optionally filtered by memory type."""
        self._verify_trip_ownership(trip_id, user_id)
        repo = self._get_repository()
        memories = repo.list_by_trip(trip_id=trip_id, user_id=user_id, memory_type=memory_type)
        return [_to_memory_response(memory) for memory in memories]

    def get_memory_media_target(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> tuple[str, Path | str, str]:
        """Resolve media delivery target: `("cloudinary", url, mime)` or `("local", path, mime)`."""
        from bson import ObjectId

        self._verify_trip_ownership(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        repo = self._get_repository()
        memory = repo.find_by_id(memory_id)
        if memory is None or memory.trip_id != trip_id or memory.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found for this trip.",
            )

        media_type = memory.content_type or "application/octet-stream"
        if memory.memory_type in (MemoryType.PHOTO, MemoryType.VIDEO) and memory.cloudinary_url:
            return "cloudinary", memory.cloudinary_url, media_type

        rel_path: str | None = None
        if memory.memory_type == MemoryType.PHOTO:
            rel_path = memory.storage_path
        elif memory.memory_type == MemoryType.VIDEO:
            frames = memory.metadata.get("frames")
            if isinstance(frames, list) and frames:
                first_frame = frames[0]
                if isinstance(first_frame, dict):
                    rel_path = first_frame.get("storage_path")
                    media_type = "image/jpeg"

        if not rel_path:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No deliverable media or thumbnail available for this memory.",
            )

        parts = [part for part in Path(rel_path).parts if part not in ("", ".")]
        safe_path = resolve_safe_path(self.settings.upload_root_path, *parts)
        if not safe_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Media file could not be found.",
            )
        return "local", safe_path, media_type

    def get_memory_media_path(
        self,
        trip_id: str,
        memory_id: str,
        user_id: str,
    ) -> tuple[Path, str]:
        """Resolve a safe local media/thumbnail file path for an owned trip memory."""
        from bson import ObjectId

        self._verify_trip_ownership(trip_id, user_id)
        if not ObjectId.is_valid(memory_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid memory ID format.",
            )
        repo = self._get_repository()
        memory = repo.find_by_id(memory_id)
        if memory is None or memory.trip_id != trip_id or memory.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Memory not found for this trip.",
            )

        rel_path: str | None = None
        media_type = memory.content_type or "application/octet-stream"
        if memory.memory_type == MemoryType.PHOTO:
            rel_path = memory.storage_path
        elif memory.memory_type == MemoryType.VIDEO:
            frames = memory.metadata.get("frames")
            if isinstance(frames, list) and frames:
                first_frame = frames[0]
                if isinstance(first_frame, dict):
                    rel_path = first_frame.get("storage_path")
                    media_type = "image/jpeg"

        if not rel_path:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No deliverable media or thumbnail available for this memory.",
            )

        parts = [part for part in Path(rel_path).parts if part not in ("", ".")]
        resolved = resolve_safe_path(self.settings.upload_root_path, *parts)
        if not resolved.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Media file not found.",
            )
        return resolved, media_type
