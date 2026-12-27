"""Video metadata extraction and representative frame sampling using OpenCV."""

from pathlib import Path
from typing import Any


def _select_frame_indices(frame_count: int, max_frames: int) -> list[int]:
    """Select up to `max_frames` evenly distributed frame indices."""
    if frame_count <= 0 or max_frames <= 0:
        return []
    if frame_count <= max_frames:
        return list(range(frame_count))
    if max_frames == 1:
        return [frame_count // 2]

    step = (frame_count - 1) / (max_frames - 1)
    indices = sorted({int(round(i * step)) for i in range(max_frames)})
    return indices[:max_frames]


def extract_video_metadata_and_frames(
    video_path: Path,
    frames_dir: Path,
    upload_root: Path,
    max_frames: int = 5,
) -> dict[str, Any]:
    """Extract basic video metadata and save representative JPEG frames.

    Raises ValueError if the file cannot be decoded as a valid video.
    """
    import cv2

    capture = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG)
    try:
        if not capture.isOpened():
            raise ValueError("Uploaded file is not a valid video.")

        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)

        if width <= 0 or height <= 0:
            raise ValueError("Unable to read video dimensions.")

        frames_dir.mkdir(parents=True, exist_ok=True)
        extracted_frames: list[dict[str, Any]] = []
        indices = _select_frame_indices(frame_count, max_frames) if frame_count > 0 else [0]

        for order, frame_idx in enumerate(indices, start=1):
            if frame_count > 0:
                capture.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            success, frame = capture.read()
            if not success or frame is None:
                continue

            frame_filename = f"frame_{order:02d}.jpg"
            frame_path = (frames_dir / frame_filename).resolve()
            if not frame_path.is_relative_to(upload_root.resolve()):
                raise ValueError("Unsafe frame output path.")

            if cv2.imwrite(str(frame_path), frame):
                timestamp = round(frame_idx / fps, 3) if fps > 0 else 0.0
                rel_path = frame_path.relative_to(upload_root.resolve()).as_posix()
                extracted_frames.append(
                    {
                        "frame_index": frame_idx,
                        "timestamp_seconds": timestamp,
                        "storage_path": rel_path,
                    }
                )

        if not extracted_frames:
            raise ValueError("Unable to extract frames from uploaded video.")

        duration_seconds = round(frame_count / fps, 3) if fps > 0 and frame_count > 0 else None
        return {
            "width": width,
            "height": height,
            "fps": round(fps, 3) if fps > 0 else None,
            "frame_count": frame_count if frame_count > 0 else None,
            "duration_seconds": duration_seconds,
            "extracted_frame_count": len(extracted_frames),
            "frames": extracted_frames,
        }
    finally:
        capture.release()
