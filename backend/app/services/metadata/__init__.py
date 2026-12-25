"""Metadata extraction service module."""

from app.services.metadata.image_metadata import extract_image_metadata
from app.services.metadata.video_metadata import extract_video_metadata_and_frames

__all__ = ["extract_image_metadata", "extract_video_metadata_and_frames"]
