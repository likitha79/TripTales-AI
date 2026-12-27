"""Lazy Cloudinary storage helper for permanent cloud media uploads and cleanup."""

import logging
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings

logger = logging.getLogger(__name__)


class CloudinaryStorageError(Exception):
    """Raised when uploading or deleting media in Cloudinary fails."""


@dataclass(frozen=True)
class CloudinaryUploadResult:
    """Metadata returned by Cloudinary after a successful upload."""

    secure_url: str
    public_id: str
    resource_type: str = "image"


def _configure_cloudinary(settings: Settings):
    """Lazy-import and configure the Cloudinary SDK using environment credentials."""
    import cloudinary
    import cloudinary.uploader

    if not settings.cloudinary_enabled:
        raise CloudinaryStorageError("Cloudinary credentials are not configured.")

    cloudinary.config(
        cloud_name=settings.cloudinary_cloud_name,
        api_key=settings.cloudinary_api_key,
        api_secret=settings.cloudinary_api_secret,
        secure=True,
    )
    return cloudinary.uploader


def upload_to_cloudinary(
    file_path: Path,
    settings: Settings,
    *,
    subfolder: str = "photos",
    resource_type: str = "image",
) -> CloudinaryUploadResult:
    """Upload a local validated file to Cloudinary under `settings.cloudinary_folder`."""
    uploader = _configure_cloudinary(settings)
    base_folder = (settings.cloudinary_folder or "triptales").strip().strip("/")
    folder = f"{base_folder}/{subfolder.strip('/')}" if subfolder else base_folder
    try:
        response = uploader.upload(
            str(file_path),
            folder=folder,
            resource_type=resource_type,
            use_filename=False,
            unique_filename=True,
        )
    except Exception as exc:
        logger.warning("Cloudinary upload failed (%s).", type(exc).__name__)
        raise CloudinaryStorageError(
            f"Cloud media upload failed ({type(exc).__name__})."
        ) from exc

    secure_url = response.get("secure_url")
    public_id = response.get("public_id")
    if not secure_url or not public_id:
        raise CloudinaryStorageError("Cloud media upload returned an incomplete response.")

    return CloudinaryUploadResult(
        secure_url=str(secure_url),
        public_id=str(public_id),
        resource_type=str(response.get("resource_type") or resource_type),
    )


def delete_from_cloudinary(
    public_id: str | None,
    settings: Settings,
    *,
    resource_type: str = "image",
) -> bool:
    """Best-effort delete of a Cloudinary asset by public_id."""
    if not public_id or not settings.cloudinary_enabled:
        return False
    try:
        uploader = _configure_cloudinary(settings)
        uploader.destroy(public_id, resource_type=resource_type, invalidate=True)
        return True
    except Exception as exc:
        logger.warning("Cloudinary delete failed for asset (%s).", type(exc).__name__)
        return False
