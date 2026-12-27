"""Service layer for People Albums: local face detection, DBSCAN clustering, and album management."""

import logging
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import Settings
from app.models.memory import MemoryType
from app.models.people import FaceRecordDocument, FaceStatus, PersonGroupDocument
from app.schemas.memory import MemoryResponse
from app.schemas.people import (
    FaceCropResponse,
    PeopleAlbumsOverviewResponse,
    PersonAlbumDetailResponse,
    PersonGroupSummary,
)
from app.services.media.media_service import _to_memory_response
from app.services.media.memory_repository import MemoryRepository
from app.services.media.storage import remove_dir_quietly, remove_file_quietly, resolve_safe_path
from app.services.people.face_engine import FaceEngine
from app.services.people.people_repository import PeopleRepository
from app.services.trips.trip_service import TripService

logger = logging.getLogger(__name__)


def _face_thumb_url(trip_id: str, face_id: str | None) -> str | None:
    if not face_id:
        return None
    return f"/api/trips/{trip_id}/people/faces/{face_id}/thumbnail"


def _to_face_response(trip_id: str, doc: FaceRecordDocument) -> FaceCropResponse:
    assert doc.id is not None
    return FaceCropResponse(
        id=doc.id,
        memory_id=doc.memory_id,
        group_id=doc.group_id,
        status=doc.status,
        bbox=doc.bbox,
        det_score=doc.det_score,
        thumbnail_url=_face_thumb_url(trip_id, doc.id),
        manual_override=doc.manual_override,
    )


def _to_group_summary(doc: PersonGroupDocument) -> PersonGroupSummary:
    assert doc.id is not None
    return PersonGroupSummary(
        id=doc.id,
        trip_id=doc.trip_id,
        name=doc.name,
        is_user_renamed=doc.is_user_renamed,
        representative_face_id=doc.representative_face_id,
        thumbnail_url=_face_thumb_url(doc.trip_id, doc.representative_face_id),
        photo_count=doc.photo_count,
        face_count=doc.face_count,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _cosine_distance(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-8:
        return 1.0
    sim = float(np.dot(a, b) / denom)
    return max(0.0, min(2.0, 1.0 - sim))


class PeopleService:
    """Coordinates local face detection, DBSCAN clustering, and People album actions."""

    def __init__(
        self,
        database: Database[dict[str, Any]] | None,
        trip_service: TripService,
        settings: Settings,
        face_engine: FaceEngine,
    ) -> None:
        self.database = database
        self.trip_service = trip_service
        self.settings = settings
        self.face_engine = face_engine

    def _get_repositories(self) -> tuple[MemoryRepository, PeopleRepository]:
        if self.database is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is unavailable.",
            )
        return MemoryRepository(self.database), PeopleRepository(self.database)

    def _next_person_name(self, existing_groups: list[PersonGroupDocument]) -> str:
        used_nums = set()
        for g in existing_groups:
            if g.name.startswith("Person "):
                suffix = g.name[len("Person "):].strip()
                if suffix.isdigit():
                    used_nums.add(int(suffix))
        n = 1
        while n in used_nums:
            n += 1
        return f"Person {n}"

    def _save_face_crop(self, user_id: str, trip_id: str, face_oid: ObjectId, crop_bytes: bytes) -> str:
        rel_parts = ["_faces", user_id, trip_id, f"{face_oid}.jpg"]
        dest = resolve_safe_path(self.settings.upload_root_path, *rel_parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(crop_bytes)
        return "/".join(rel_parts)

    def _delete_crop_files(self, faces: list[FaceRecordDocument]) -> None:
        upload_root = self.settings.upload_root_path
        for face in faces:
            if not face.crop_storage_path:
                continue
            parts = [p for p in Path(face.crop_storage_path).parts if p not in ("", ".")]
            if not parts:
                continue
            try:
                path = resolve_safe_path(upload_root, *parts)
                remove_file_quietly(path)
                parent = path.parent
                if upload_root in parent.parents and parent.exists() and not any(parent.iterdir()):
                    remove_dir_quietly(parent)
            except HTTPException:
                pass

    def _recalculate_groups(self, trip_id: str, user_id: str, repo: PeopleRepository) -> None:
        """Recompute photo_count, face_count, and representative_face_id for all trip groups."""
        groups = repo.list_groups(trip_id, user_id)
        faces = repo.list_faces(trip_id, user_id, status=FaceStatus.GROUPED)
        by_group: dict[str, list[FaceRecordDocument]] = defaultdict(list)
        for f in faces:
            if f.group_id:
                by_group[f.group_id].append(f)

        for group in groups:
            assert group.id is not None
            g_faces = by_group.get(group.id, [])
            if not g_faces:
                repo.delete_group(trip_id, group.id, user_id)
                continue
            unique_photos = {f.memory_id for f in g_faces}
            rep_id = group.representative_face_id
            if not rep_id or not any(f.id == rep_id for f in g_faces):
                best_face = max(g_faces, key=lambda f: f.det_score)
                rep_id = best_face.id
            repo.update_group(
                trip_id,
                group.id,
                user_id,
                {
                    "photo_count": len(unique_photos),
                    "face_count": len(g_faces),
                    "representative_face_id": ObjectId(rep_id) if rep_id else None,
                },
            )

    def _cluster_faces(self, trip_id: str, user_id: str, repo: PeopleRepository) -> None:
        """Match confident ungrouped faces to existing groups or cluster with DBSCAN."""
        existing_groups = repo.list_groups(trip_id, user_id)
        grouped_faces = repo.list_faces(trip_id, user_id, status=FaceStatus.GROUPED)
        ungrouped_faces = repo.list_faces(trip_id, user_id, status=FaceStatus.UNGROUPED)

        # Build existing group centroids from non-excluded grouped faces
        group_vecs: dict[str, list[np.ndarray]] = defaultdict(list)
        for f in grouped_faces:
            if f.group_id and f.embedding:
                group_vecs[f.group_id].append(np.asarray(f.embedding, dtype=np.float32))

        group_centroids: dict[str, np.ndarray] = {}
        for gid, vecs in group_vecs.items():
            mean_vec = np.mean(np.stack(vecs, axis=0), axis=0)
            norm = float(np.linalg.norm(mean_vec))
            if norm > 1e-8:
                group_centroids[gid] = mean_vec / norm

        eps = self.settings.people_face_cluster_eps
        uncertain_eps = self.settings.people_face_uncertain_eps
        confident_det = self.settings.people_face_confident_det_score
        min_px = self.settings.people_face_min_size_px

        remaining_for_dbscan: list[tuple[FaceRecordDocument, np.ndarray]] = []

        for face in ungrouped_faces:
            if face.manual_override or not face.embedding:
                continue
            box_w = (face.bbox[2] - face.bbox[0]) if len(face.bbox) == 4 else 0.0
            box_h = (face.bbox[3] - face.bbox[1]) if len(face.bbox) == 4 else 0.0
            if face.det_score < confident_det or min(box_w, box_h) < min_px:
                # Uncertain / low-confidence face: keep ungrouped for manual review
                continue

            vec = np.asarray(face.embedding, dtype=np.float32)
            if group_centroids:
                dists = sorted(
                    ((_cosine_distance(vec, c), gid) for gid, c in group_centroids.items()),
                    key=lambda x: x[0],
                )
                best_dist, best_gid = dists[0]
                second_dist = dists[1][0] if len(dists) > 1 else 2.0

                if best_dist <= eps and (second_dist - best_dist >= 0.06 or second_dist > uncertain_eps):
                    assert face.id is not None
                    repo.update_face(
                        trip_id,
                        face.id,
                        user_id,
                        {"group_id": ObjectId(best_gid), "status": FaceStatus.GROUPED.value},
                    )
                    continue
                if best_dist <= uncertain_eps:
                    # Borderline or ambiguous between two groups: leave ungrouped
                    continue

            remaining_for_dbscan.append((face, vec))

        if remaining_for_dbscan:
            from sklearn.cluster import DBSCAN

            matrix = np.stack([vec for _, vec in remaining_for_dbscan], axis=0)
            labels = DBSCAN(eps=eps, min_samples=1, metric="cosine").fit_predict(matrix)
            clusters: dict[int, list[FaceRecordDocument]] = defaultdict(list)
            for (face, _), label in zip(remaining_for_dbscan, labels):
                clusters[int(label)].append(face)

            for _, cluster_faces in sorted(clusters.items(), key=lambda x: x[0]):
                best_face = max(cluster_faces, key=lambda f: f.det_score)
                name = self._next_person_name(existing_groups)
                new_group = repo.insert_group(
                    PersonGroupDocument(
                        trip_id=trip_id,
                        user_id=user_id,
                        name=name,
                        representative_face_id=best_face.id,
                        photo_count=len({f.memory_id for f in cluster_faces}),
                        face_count=len(cluster_faces),
                    )
                )
                existing_groups.append(new_group)
                assert new_group.id is not None
                for f in cluster_faces:
                    assert f.id is not None
                    repo.update_face(
                        trip_id,
                        f.id,
                        user_id,
                        {"group_id": ObjectId(new_group.id), "status": FaceStatus.GROUPED.value},
                    )

        self._recalculate_groups(trip_id, user_id, repo)

    def scan_and_cluster_trip(
        self,
        trip_id: str,
        user_id: str,
        rescan: bool = False,
    ) -> PeopleAlbumsOverviewResponse:
        """Detect faces in unscanned trip photos and cluster them into People albums."""
        self.trip_service.get_trip(trip_id, user_id)
        mem_repo, people_repo = self._get_repositories()

        if not people_repo.is_grouping_enabled(trip_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="People grouping is disabled for this trip. Enable it first to scan faces.",
            )

        if rescan:
            existing_faces = people_repo.list_faces(trip_id, user_id)
            non_manual = [f for f in existing_faces if not f.manual_override]
            for f in non_manual:
                if f.id:
                    people_repo.faces_col.delete_one({"_id": ObjectId(f.id)})
            self._delete_crop_files(non_manual)

        photos = mem_repo.list_by_trip(trip_id, user_id, memory_type=MemoryType.PHOTO)
        existing_faces = people_repo.list_faces(trip_id, user_id)
        scanned_memory_ids = {f.memory_id for f in existing_faces}

        upload_root = self.settings.upload_root_path
        for photo in photos:
            if photo.id is None or photo.id in scanned_memory_ids or not photo.storage_path:
                continue
            parts = [p for p in Path(photo.storage_path).parts if p not in ("", ".")]
            if not parts:
                continue
            try:
                photo_path = resolve_safe_path(upload_root, *parts)
            except HTTPException:
                continue

            detected = self.face_engine.detect_faces(photo_path)
            for det in detected:
                face_oid = ObjectId()
                crop_path = self._save_face_crop(user_id, trip_id, face_oid, det.crop_bytes)
                now = datetime.now(timezone.utc)
                doc = FaceRecordDocument(
                    id=str(face_oid),
                    trip_id=trip_id,
                    user_id=user_id,
                    memory_id=photo.id,
                    group_id=None,
                    status=FaceStatus.UNGROUPED,
                    bbox=det.bbox,
                    det_score=det.det_score,
                    embedding=det.embedding,
                    crop_storage_path=crop_path,
                    manual_override=False,
                    created_at=now,
                    updated_at=now,
                )
                mongo_doc = doc.to_mongo_dict()
                mongo_doc["_id"] = face_oid
                people_repo.faces_col.insert_one(mongo_doc)

        self._cluster_faces(trip_id, user_id, people_repo)
        return self.get_people_overview(trip_id, user_id)

    def get_people_overview(self, trip_id: str, user_id: str) -> PeopleAlbumsOverviewResponse:
        """Return all People album summaries and ungrouped/uncertain faces for a trip."""
        self.trip_service.get_trip(trip_id, user_id)
        mem_repo, people_repo = self._get_repositories()
        enabled = people_repo.is_grouping_enabled(trip_id, user_id)
        if not enabled:
            return PeopleAlbumsOverviewResponse(trip_id=trip_id, enabled=False)

        groups = people_repo.list_groups(trip_id, user_id)
        ungrouped = [
            f
            for f in people_repo.list_faces(trip_id, user_id, status=FaceStatus.UNGROUPED)
        ]
        all_faces = people_repo.list_faces(trip_id, user_id)
        photos = mem_repo.list_by_trip(trip_id, user_id, memory_type=MemoryType.PHOTO)

        return PeopleAlbumsOverviewResponse(
            trip_id=trip_id,
            enabled=True,
            groups=[_to_group_summary(g) for g in groups],
            ungrouped_faces=[_to_face_response(trip_id, f) for f in ungrouped],
            total_photos_scanned=len(photos),
            total_faces_detected=len([f for f in all_faces if f.status != FaceStatus.EXCLUDED]),
        )

    def get_person_album_detail(
        self,
        trip_id: str,
        group_id: str,
        user_id: str,
    ) -> PersonAlbumDetailResponse:
        """Return all trip photos and face crops belonging to a single Person album."""
        self.trip_service.get_trip(trip_id, user_id)
        mem_repo, people_repo = self._get_repositories()
        group = people_repo.find_group(trip_id, group_id, user_id)
        if group is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Person album not found.",
            )
        faces = [
            f
            for f in people_repo.list_faces(trip_id, user_id, group_id=group_id, status=FaceStatus.GROUPED)
        ]
        mem_ids = {f.memory_id for f in faces}
        memories = mem_repo.list_by_trip(trip_id, user_id, memory_type=MemoryType.PHOTO)
        matching_photos = [_to_memory_response(m) for m in memories if m.id in mem_ids]
        return PersonAlbumDetailResponse(
            group=_to_group_summary(group),
            photos=matching_photos,
            faces=[_to_face_response(trip_id, f) for f in faces],
        )

    def rename_person(
        self,
        trip_id: str,
        group_id: str,
        user_id: str,
        name: str,
    ) -> PersonGroupSummary:
        """Rename a Person album."""
        self.trip_service.get_trip(trip_id, user_id)
        _, people_repo = self._get_repositories()
        updated = people_repo.update_group(
            trip_id,
            group_id,
            user_id,
            {"name": name.strip(), "is_user_renamed": True},
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Person album not found.",
            )
        return _to_group_summary(updated)

    def merge_people(
        self,
        trip_id: str,
        user_id: str,
        source_group_id: str,
        target_group_id: str,
    ) -> PersonGroupSummary:
        """Merge source Person album into target Person album."""
        self.trip_service.get_trip(trip_id, user_id)
        if source_group_id == target_group_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Source and target person albums must be different.",
            )
        _, people_repo = self._get_repositories()
        source = people_repo.find_group(trip_id, source_group_id, user_id)
        target = people_repo.find_group(trip_id, target_group_id, user_id)
        if source is None or target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Person album not found.",
            )

        source_faces = people_repo.list_faces(trip_id, user_id, group_id=source_group_id)
        for f in source_faces:
            assert f.id is not None
            people_repo.update_face(
                trip_id,
                f.id,
                user_id,
                {
                    "group_id": ObjectId(target_group_id),
                    "status": FaceStatus.GROUPED.value,
                    "manual_override": True,
                },
            )
        people_repo.delete_group(trip_id, source_group_id, user_id)
        self._recalculate_groups(trip_id, user_id, people_repo)
        refreshed = people_repo.find_group(trip_id, target_group_id, user_id)
        assert refreshed is not None
        return _to_group_summary(refreshed)

    def separate_face(
        self,
        trip_id: str,
        face_id: str,
        user_id: str,
        target_group_id: str | None = None,
        new_name: str | None = None,
    ) -> PersonGroupSummary:
        """Separate an incorrectly merged face into a new Person group or move it to target_group_id."""
        self.trip_service.get_trip(trip_id, user_id)
        _, people_repo = self._get_repositories()
        face = people_repo.find_face(trip_id, face_id, user_id)
        if face is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Face record not found.",
            )

        if target_group_id is not None:
            target = people_repo.find_group(trip_id, target_group_id, user_id)
            if target is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target person album not found.",
                )
            dest_group = target
        else:
            existing_groups = people_repo.list_groups(trip_id, user_id)
            chosen_name = (new_name or "").strip() or self._next_person_name(existing_groups)
            dest_group = people_repo.insert_group(
                PersonGroupDocument(
                    trip_id=trip_id,
                    user_id=user_id,
                    name=chosen_name,
                    is_user_renamed=bool(new_name and new_name.strip()),
                    representative_face_id=face.id,
                    photo_count=1,
                    face_count=1,
                )
            )

        assert dest_group.id is not None and face.id is not None
        people_repo.update_face(
            trip_id,
            face.id,
            user_id,
            {
                "group_id": ObjectId(dest_group.id),
                "status": FaceStatus.GROUPED.value,
                "manual_override": True,
            },
        )
        self._recalculate_groups(trip_id, user_id, people_repo)
        refreshed = people_repo.find_group(trip_id, dest_group.id, user_id)
        assert refreshed is not None
        return _to_group_summary(refreshed)

    def exclude_face_or_photo(
        self,
        trip_id: str,
        face_id: str,
        user_id: str,
        exclude_entire_photo: bool = False,
    ) -> PeopleAlbumsOverviewResponse:
        """Exclude a face (or all faces in its photograph) from People albums."""
        self.trip_service.get_trip(trip_id, user_id)
        _, people_repo = self._get_repositories()
        face = people_repo.find_face(trip_id, face_id, user_id)
        if face is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Face record not found.",
            )

        targets = (
            people_repo.list_faces(trip_id, user_id, memory_id=face.memory_id)
            if exclude_entire_photo
            else [face]
        )
        for target in targets:
            assert target.id is not None
            people_repo.update_face(
                trip_id,
                target.id,
                user_id,
                {
                    "group_id": None,
                    "status": FaceStatus.EXCLUDED.value,
                    "manual_override": True,
                },
            )
        self._recalculate_groups(trip_id, user_id, people_repo)
        return self.get_people_overview(trip_id, user_id)

    def set_privacy(
        self,
        trip_id: str,
        user_id: str,
        enabled: bool,
    ) -> PeopleAlbumsOverviewResponse:
        """Enable or disable People grouping; disabling deletes all stored face data for this trip."""
        self.trip_service.get_trip(trip_id, user_id)
        _, people_repo = self._get_repositories()
        people_repo.set_grouping_enabled(trip_id, user_id, enabled)
        if not enabled:
            removed_faces = people_repo.delete_all_trip_people_data(trip_id, user_id)
            self._delete_crop_files(removed_faces)
        return self.get_people_overview(trip_id, user_id)

    def handle_memory_deleted(self, trip_id: str, memory_id: str, user_id: str) -> None:
        """Clean up face records and recalculate affected People albums when a photo is deleted."""
        if self.database is None:
            return
        people_repo = PeopleRepository(self.database)
        removed = people_repo.delete_faces_for_memory(trip_id, memory_id, user_id)
        if removed:
            self._delete_crop_files(removed)
            self._recalculate_groups(trip_id, user_id, people_repo)

    def get_face_thumbnail_path(self, trip_id: str, face_id: str, user_id: str) -> Path:
        """Resolve the local face crop path for an owned trip face record."""
        self.trip_service.get_trip(trip_id, user_id)
        _, people_repo = self._get_repositories()
        face = people_repo.find_face(trip_id, face_id, user_id)
        if face is None or not face.crop_storage_path:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Face thumbnail not found.",
            )
        parts = [p for p in Path(face.crop_storage_path).parts if p not in ("", ".")]
        path = resolve_safe_path(self.settings.upload_root_path, *parts)
        if not path.exists() or not path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Face thumbnail file not found.",
            )
        return path
