"""People Albums API routes (face detection, clustering, manual review, and privacy)."""

from fastapi import APIRouter, Body, Depends, status
from fastapi.responses import FileResponse

from app.schemas.auth import UserResponse
from app.schemas.people import (
    FaceExcludeRequest,
    FaceSeparateRequest,
    PeopleAlbumsOverviewResponse,
    PeoplePrivacyRequest,
    PeopleScanRequest,
    PersonAlbumDetailResponse,
    PersonGroupSummary,
    PersonMergeRequest,
    PersonRenameRequest,
)
from app.services.auth.dependencies import get_current_user
from app.services.people.dependencies import get_people_service
from app.services.people.people_service import PeopleService

router = APIRouter(prefix="/api/trips/{trip_id}/people", tags=["People Albums"])


@router.get(
    "",
    response_model=PeopleAlbumsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="List People albums and ungrouped faces for a trip",
)
def read_people_overview(
    trip_id: str,
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PeopleAlbumsOverviewResponse:
    return people_service.get_people_overview(trip_id, current_user.id)


@router.post(
    "/scan",
    response_model=PeopleAlbumsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Detect faces and cluster People albums for a trip",
)
def scan_people_albums(
    trip_id: str,
    payload: PeopleScanRequest = Body(default_factory=PeopleScanRequest),
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PeopleAlbumsOverviewResponse:
    return people_service.scan_and_cluster_trip(trip_id, current_user.id, rescan=payload.rescan)


@router.post(
    "/privacy",
    response_model=PeopleAlbumsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Enable or disable People grouping (disabling deletes stored face data)",
)
def update_people_privacy(
    trip_id: str,
    payload: PeoplePrivacyRequest,
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PeopleAlbumsOverviewResponse:
    return people_service.set_privacy(trip_id, current_user.id, payload.enabled)


@router.post(
    "/merge",
    response_model=PersonGroupSummary,
    status_code=status.HTTP_200_OK,
    summary="Merge two People albums belonging to the same person",
)
def merge_people_albums(
    trip_id: str,
    payload: PersonMergeRequest,
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PersonGroupSummary:
    return people_service.merge_people(
        trip_id, current_user.id, payload.source_group_id, payload.target_group_id
    )


@router.post(
    "/faces/{face_id}/separate",
    response_model=PersonGroupSummary,
    status_code=status.HTTP_200_OK,
    summary="Separate an incorrectly merged face or assign an ungrouped face",
)
def separate_face_endpoint(
    trip_id: str,
    face_id: str,
    payload: FaceSeparateRequest = Body(default_factory=FaceSeparateRequest),
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PersonGroupSummary:
    return people_service.separate_face(
        trip_id,
        face_id,
        current_user.id,
        target_group_id=payload.target_group_id,
        new_name=payload.new_name,
    )


@router.post(
    "/faces/{face_id}/exclude",
    response_model=PeopleAlbumsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Exclude a face or photograph from People albums",
)
def exclude_face_endpoint(
    trip_id: str,
    face_id: str,
    payload: FaceExcludeRequest = Body(default_factory=FaceExcludeRequest),
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PeopleAlbumsOverviewResponse:
    return people_service.exclude_face_or_photo(
        trip_id,
        face_id,
        current_user.id,
        exclude_entire_photo=payload.exclude_entire_photo,
    )


@router.get(
    "/faces/{face_id}/thumbnail",
    status_code=status.HTTP_200_OK,
    summary="Stream face crop thumbnail for an owned trip face",
)
def read_face_thumbnail(
    trip_id: str,
    face_id: str,
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> FileResponse:
    path = people_service.get_face_thumbnail_path(trip_id, face_id, current_user.id)
    return FileResponse(path=path, media_type="image/jpeg")


@router.get(
    "/{group_id}",
    response_model=PersonAlbumDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get photos and faces in a specific Person album",
)
def read_person_album_detail(
    trip_id: str,
    group_id: str,
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PersonAlbumDetailResponse:
    return people_service.get_person_album_detail(trip_id, group_id, current_user.id)


@router.patch(
    "/{group_id}",
    response_model=PersonGroupSummary,
    status_code=status.HTTP_200_OK,
    summary="Rename a Person album",
)
def rename_person_album(
    trip_id: str,
    group_id: str,
    payload: PersonRenameRequest,
    current_user: UserResponse = Depends(get_current_user),
    people_service: PeopleService = Depends(get_people_service),
) -> PersonGroupSummary:
    return people_service.rename_person(trip_id, group_id, current_user.id, payload.name)
