"""AI-based image understanding API routes."""

from fastapi import APIRouter, Depends, status

from app.controllers.memory_analysis_controller import (
    analyze_photo_memory,
    get_photo_analysis,
)
from app.schemas.auth import UserResponse
from app.schemas.image_analysis import ImageAnalysisResponse
from app.services.auth.dependencies import get_current_user
from app.services.computer_vision.dependencies import get_computer_vision_service
from app.services.computer_vision.vision_service import ComputerVisionService

router = APIRouter(prefix="/api/memories", tags=["Image Analysis"])


@router.post(
    "/{memory_id}/analyze",
    response_model=ImageAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze an uploaded photo memory with Groq Vision",
)
async def analyze_memory(
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    vision_service: ComputerVisionService = Depends(get_computer_vision_service),
) -> ImageAnalysisResponse:
    """Run structured AI image understanding on an owned photo memory."""
    return await analyze_photo_memory(memory_id, current_user.id, vision_service)


@router.get(
    "/{memory_id}/analysis",
    response_model=ImageAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Get stored AI analysis for a photo memory",
)
def read_memory_analysis(
    memory_id: str,
    current_user: UserResponse = Depends(get_current_user),
    vision_service: ComputerVisionService = Depends(get_computer_vision_service),
) -> ImageAnalysisResponse:
    """Retrieve stored AI image understanding results for an owned photo memory."""
    return get_photo_analysis(memory_id, current_user.id, vision_service)
