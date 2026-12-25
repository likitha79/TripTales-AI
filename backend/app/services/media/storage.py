"""Safe local filesystem storage utilities for uploaded media files."""

import re
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status

UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MiB
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_original_filename(filename: str | None) -> str:
    """Sanitize user-supplied filename for display metadata only (never for disk paths)."""
    if not filename:
        return "unnamed"
    basename = Path(filename.replace("\\", "/")).name
    cleaned = _SAFE_NAME_RE.sub("_", basename).strip("._")
    return (cleaned or "unnamed")[:120]


def get_validated_extension(filename: str | None, allowed_extensions: set[str]) -> str:
    """Extract lowercase extension and ensure it is in the allowlist."""
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must have a valid filename.",
        )
    extension = Path(filename.replace("\\", "/")).suffix.lower()
    if extension not in allowed_extensions:
        allowed_list = ", ".join(sorted(allowed_extensions))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type. Allowed extensions: {allowed_list}.",
        )
    return extension


def validate_content_type(content_type: str | None, allowed_mime_types: set[str]) -> str:
    """Validate uploaded MIME type against an explicit allowlist."""
    normalized = (content_type or "").split(";")[0].strip().lower()
    if normalized not in allowed_mime_types:
        allowed_list = ", ".join(sorted(allowed_mime_types))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type. Allowed types: {allowed_list}.",
        )
    return normalized


def generate_safe_filename(extension: str) -> str:
    """Generate a unique UUID-based filename using a validated extension."""
    return f"{uuid4().hex}{extension.lower()}"


def resolve_safe_path(upload_root: Path, *parts: str) -> Path:
    """Resolve a path strictly inside `upload_root` to prevent path traversal."""
    root = upload_root.resolve()
    candidate = root.joinpath(*parts).resolve()
    if not candidate.is_relative_to(root):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage path.",
        )
    return candidate


def save_upload_file_with_limit(
    upload_file: UploadFile,
    destination: Path,
    max_bytes: int,
) -> int:
    """Stream an UploadFile to `destination`, enforcing `max_bytes` and non-empty content."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    total_bytes = 0
    try:
        upload_file.file.seek(0)
        with destination.open("wb") as buffer:
            while True:
                chunk = upload_file.file.read(UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
                    )
                buffer.write(chunk)
    except HTTPException:
        remove_file_quietly(destination)
        raise
    except OSError as exc:
        remove_file_quietly(destination)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store uploaded file.",
        ) from exc

    if total_bytes == 0:
        remove_file_quietly(destination)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    return total_bytes


def remove_file_quietly(path: Path) -> None:
    """Best-effort file cleanup."""
    try:
        if path.exists() and path.is_file():
            path.unlink()
    except OSError:
        pass


def remove_dir_quietly(path: Path) -> None:
    """Best-effort directory cleanup."""
    try:
        if path.exists() and path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass
