"""Controller functions for AI-based image understanding endpoints."""

from app.schemas.image_analysis import ImageAnalysisResponse
from app.services.computer_vision.vision_service import ComputerVisionService


async def analyze_photo_memory(
    memory_id: str,
    user_id: str,
    vision_service: ComputerVisionService,
) -> ImageAnalysisResponse:
    """Coordinate AI vision analysis for an uploaded photo memory."""
    return await vision_service.analyze_photo_memory(memory_id, user_id)


def get_photo_analysis(
    memory_id: str,
    user_id: str,
    vision_service: ComputerVisionService,
) -> ImageAnalysisResponse:
    """Coordinate retrieving persisted AI analysis for a photo memory."""
    return vision_service.get_photo_analysis(memory_id, user_id)
