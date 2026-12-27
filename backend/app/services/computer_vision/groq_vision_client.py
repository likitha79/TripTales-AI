"""Official Groq Cloud Vision API client for structured photo understanding."""

import base64
import json
import time
from pathlib import Path

import httpx
from groq import APIConnectionError, APIError, APITimeoutError, AsyncGroq
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.image_analysis import ImageAnalysisResult
from app.utils.metrics import record_groq_call
from app.utils.observability import extract_groq_usage, trace_operation

# Groq Cloud multimodal models currently available and supporting image inputs.
SUPPORTED_GROQ_VISION_MODELS = frozenset(
    {
        "qwen/qwen3.8-27b",
    }
)

_VISION_SYSTEM_PROMPT = (
    "You are a careful travel photography analyst. Analyze only what is directly visible "
    "in the photograph. Never invent landmark names, cities, countries, or facts. "
    "If a landmark or location is not clearly identifiable from visual evidence, set "
    "possible_location to null and explain any uncertainty in uncertainty_notes. "
    "Return a single valid JSON object with exactly these keys:\n"
    "- scene_description (string): factual description of the overall scene.\n"
    "- caption (string): concise 1-sentence travel journal caption.\n"
    "- objects_detected (array of strings): visible objects.\n"
    "- buildings_and_landmarks (array of strings): recognizable buildings/landmarks or architectural types.\n"
    "- natural_elements (array of strings): sky, water, mountains, trees, weather, etc.\n"
    "- activities (array of strings): visible human or travel activities, empty if none.\n"
    "- possible_location (string or null): only if supported by clear visual evidence (e.g., signage or unmistakable landmark).\n"
    "- location_evidence (string or null): specific visual clue supporting possible_location, or null.\n"
    "- confidence (string): one of 'high', 'medium', or 'low'.\n"
    "- uncertainty_notes (string or null): clarify any ambiguous or uncertain identifications."
)


class VisionConfigurationError(Exception):
    """Raised when Groq API key or vision model configuration is missing or unsupported."""


class VisionModelUnsupportedError(VisionConfigurationError):
    """Raised when the configured Groq model does not support image inputs."""


class VisionTimeoutError(Exception):
    """Raised when the Groq Vision API call times out."""


class VisionProviderError(Exception):
    """Raised when Groq Vision API returns an error or invalid response payload."""


def validate_vision_configuration(settings: Settings) -> tuple[str, str]:
    """Verify Groq API key and vision-capable model without silently switching models."""
    api_key = (settings.groq_api_key or "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        raise VisionConfigurationError("Groq API key is not configured.")

    model = (settings.groq_vision_model or "").strip()
    if not model:
        raise VisionModelUnsupportedError("Groq vision model is not configured.")

    if model not in SUPPORTED_GROQ_VISION_MODELS:
        supported = ", ".join(sorted(SUPPORTED_GROQ_VISION_MODELS))
        raise VisionModelUnsupportedError(
            f"Configured Groq model '{model}' does not support image inputs. "
            f"Supported vision models: {supported}."
        )

    return api_key, model


def _encode_image_bytes_data_url(raw_bytes: bytes, content_type: str) -> str:
    """Encode raw image bytes as a base64 data URL."""
    if not raw_bytes:
        raise ValueError("Image data is empty.")
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


def _encode_image_data_url(image_path: Path, content_type: str) -> str:
    """Read an image from disk and encode it as a base64 data URL."""
    raw_bytes = image_path.read_bytes()
    if not raw_bytes:
        raise ValueError("Image file on disk is empty.")
    return _encode_image_bytes_data_url(raw_bytes, content_type)


async def _fetch_remote_image_data_url(
    image_url: str,
    content_type: str,
    timeout_seconds: float,
) -> str:
    """Download an image from a remote URL (e.g. Cloudinary) and encode as a data URL."""
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=True) as http_client:
            resp = await http_client.get(image_url)
            resp.raise_for_status()
            raw_bytes = resp.content
    except httpx.TimeoutException as exc:
        raise VisionTimeoutError("Timed out downloading image for analysis.") from exc
    except httpx.HTTPError as exc:
        raise VisionProviderError("Failed to retrieve uploaded image from cloud storage.") from exc

    resolved_type = (resp.headers.get("content-type") or content_type).split(";")[0].strip()
    if not resolved_type.startswith("image/"):
        resolved_type = content_type
    return _encode_image_bytes_data_url(raw_bytes, resolved_type)


def _extract_json_content(raw_content: str) -> dict[str, object]:
    """Parse JSON returned by the model, stripping optional markdown fences."""
    cleaned = raw_content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("AI response JSON must be an object.")
    return parsed


class GroqVisionClient:
    """Asynchronous client wrapping the official Groq SDK for vision analysis."""

    async def analyze_image(
        self,
        image_path: Path | None,
        content_type: str,
        settings: Settings,
        image_url: str | None = None,
    ) -> ImageAnalysisResult:
        """Send an image to Groq Vision API and return validated structured analysis."""
        api_key, model = validate_vision_configuration(settings)
        if image_path is not None:
            data_url = _encode_image_data_url(image_path, content_type)
        elif image_url:
            data_url = await _fetch_remote_image_data_url(
                image_url=image_url,
                content_type=content_type,
                timeout_seconds=settings.groq_timeout_seconds,
            )
        else:
            raise ValueError("Either image_path or image_url must be provided.")

        client = AsyncGroq(
            api_key=api_key,
            timeout=settings.groq_timeout_seconds,
        )

        with trace_operation(
            "groq.vision.analyze_image",
            as_type="generation",
            model=model,
            model_parameters={"temperature": 0.2, "max_completion_tokens": 1024},
            input_data={
                "content_type": content_type,
                "prompt": _VISION_SYSTEM_PROMPT,
                "image_url": "[REDACTED_BASE64_IMAGE]",
            },
            metadata={"provider": "groq", "operation": "vision_analysis"},
        ) as obs:
            groq_start = time.perf_counter()
            try:
                completion = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": _VISION_SYSTEM_PROMPT},
                                {"type": "image_url", "image_url": {"url": data_url}},
                            ],
                        }
                    ],
                    temperature=0.2,
                    max_completion_tokens=1024,
                    response_format={"type": "json_object"},
                )
            except APITimeoutError as exc:
                record_groq_call("vision_analyze", model, time.perf_counter() - groq_start, error_type="timeout")
                err = VisionTimeoutError("Groq Vision API request timed out.")
                obs.record_error(err)
                raise err from exc
            except (APIConnectionError, APIError) as exc:
                record_groq_call("vision_analyze", model, time.perf_counter() - groq_start, error_type="provider_error")
                err = VisionProviderError(
                    f"Groq Vision API request failed ({type(exc).__name__})."
                )
                obs.record_error(err)
                raise err from exc
            finally:
                await client.close()

            groq_duration = time.perf_counter() - groq_start
            choices = getattr(completion, "choices", None) or []
            if not choices or getattr(choices[0], "message", None) is None:
                record_groq_call("vision_analyze", model, groq_duration, error_type="empty_response")
                err = VisionProviderError("Groq Vision API returned no completion choices.")
                obs.record_error(err)
                raise err

            raw_content = choices[0].message.content
            if not isinstance(raw_content, str) or not raw_content.strip():
                record_groq_call("vision_analyze", model, groq_duration, error_type="empty_response")
                err = VisionProviderError("Groq Vision API returned an empty response.")
                obs.record_error(err)
                raise err

            usage_details = extract_groq_usage(completion)
            try:
                parsed_json = _extract_json_content(raw_content)
                validated = ImageAnalysisResult.model_validate(parsed_json)
            except (json.JSONDecodeError, ValueError, ValidationError) as exc:
                record_groq_call(
                    "vision_analyze",
                    model,
                    groq_duration,
                    error_type="invalid_json",
                    usage_details=usage_details,
                )
                err = VisionProviderError(
                    "Groq Vision API returned an invalid structured response."
                )
                obs.record_error(err)
                raise err from exc

            record_groq_call(
                "vision_analyze",
                model,
                groq_duration,
                usage_details=usage_details,
            )
            obs.update(
                output=validated.model_dump(),
                usage_details=usage_details,
                metadata={"status": "success"},
            )
            return validated
