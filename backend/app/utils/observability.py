"""Langfuse observability and LLM tracing utilities for TripTales AI."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langfuse import Langfuse, propagate_attributes

from app.core.config import Settings

logger = logging.getLogger(__name__)

_PLACEHOLDER_VALUES = frozenset(
    {
        "",
        "your_langfuse_public_key_here",
        "your_langfuse_secret_key_here",
        "your_groq_api_key_here",
        "your_jwt_secret_key_here",
        "your_huggingface_api_token_here",
    }
)

_SENSITIVE_KEY_MARKERS = (
    "api_key",
    "secret",
    "password",
    "passwd",
    "token",
    "authorization",
    "jwt",
    "bearer",
    "cookie",
    "private_key",
)

_BASE64_IMAGE_URL_RE = re.compile(
    r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+",
    re.IGNORECASE,
)
_SECRET_TOKEN_RE = re.compile(
    r"\b(?:gsk_[A-Za-z0-9_-]{10,}|sk-lf-[A-Za-z0-9_-]{10,}|pk-lf-[A-Za-z0-9_-]{10,}|hf_[A-Za-z0-9]{10,}|Bearer\s+[A-Za-z0-9._-]{10,})\b"
)


def _is_configured_value(value: str | None) -> bool:
    """Return True if a credential value is present and not a template placeholder."""
    if value is None:
        return False
    cleaned = value.strip()
    return bool(cleaned) and cleaned not in _PLACEHOLDER_VALUES


def sanitize_string(text: str, max_length: int = 2000) -> str:
    """Redact base64 image payloads and credential patterns from text."""
    cleaned = _BASE64_IMAGE_URL_RE.sub("[REDACTED_BASE64_IMAGE]", text)
    cleaned = _SECRET_TOKEN_RE.sub("[REDACTED_SECRET]", cleaned)
    if len(cleaned) > max_length:
        return cleaned[:max_length] + "... [truncated]"
    return cleaned


def sanitize_for_observability(value: Any, max_string_length: int = 2000) -> Any:
    """Recursively sanitize payloads so secrets and base64 images are never sent to Langfuse."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return sanitize_string(value, max_length=max_string_length)
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            key_lower = key_str.lower()
            if any(marker in key_lower for marker in _SENSITIVE_KEY_MARKERS):
                sanitized[key_str] = "[REDACTED]"
            elif key_lower in {"image_url", "data_url"} and isinstance(v, str):
                sanitized[key_str] = sanitize_string(v, max_length=max_string_length)
            else:
                sanitized[key_str] = sanitize_for_observability(
                    v, max_string_length=max_string_length
                )
        return sanitized
    if isinstance(value, (list, tuple)):
        return [
            sanitize_for_observability(item, max_string_length=max_string_length)
            for item in value
        ]
    return sanitize_string(str(value), max_length=max_string_length)


def extract_groq_usage(completion: Any) -> dict[str, int] | None:
    """Extract token usage from a Groq completion object in Langfuse usage_details format."""
    usage = getattr(completion, "usage", None)
    if usage is None:
        return None
    details: dict[str, int] = {}
    prompt_tokens = getattr(usage, "prompt_tokens", None)
    completion_tokens = getattr(usage, "completion_tokens", None)
    total_tokens = getattr(usage, "total_tokens", None)

    if isinstance(prompt_tokens, int):
        details["input"] = prompt_tokens
    if isinstance(completion_tokens, int):
        details["output"] = completion_tokens
    if isinstance(total_tokens, int):
        details["total"] = total_tokens

    return details or None


class ObservationHandle:
    """Safe wrapper around an active Langfuse observation (or no-op when disabled)."""

    def __init__(self, observation: Any | None = None) -> None:
        self._observation = observation
        self._start_time = time.perf_counter()
        self._error_recorded = False

    @property
    def elapsed_ms(self) -> float:
        """Return elapsed milliseconds since the observation started."""
        return round((time.perf_counter() - self._start_time) * 1000.0, 2)

    def update(
        self,
        *,
        output: Any | None = None,
        metadata: dict[str, Any] | None = None,
        usage_details: dict[str, int] | None = None,
        model: str | None = None,
        level: str | None = None,
        status_message: str | None = None,
    ) -> None:
        """Safely update the observation with sanitized data and latency."""
        if self._observation is None:
            return
        merged_metadata: dict[str, Any] = {"latency_ms": self.elapsed_ms}
        if metadata:
            sanitized_meta = sanitize_for_observability(metadata)
            if isinstance(sanitized_meta, dict):
                merged_metadata.update(sanitized_meta)

        kwargs: dict[str, Any] = {"metadata": merged_metadata}
        if output is not None:
            kwargs["output"] = sanitize_for_observability(output)
        if usage_details:
            kwargs["usage_details"] = usage_details
        if model is not None:
            kwargs["model"] = model
        if level is not None:
            kwargs["level"] = level
        if status_message is not None:
            kwargs["status_message"] = sanitize_string(status_message, max_length=500)

        try:
            self._observation.update(**kwargs)
        except Exception as exc:
            logger.debug("Failed to update Langfuse observation (%s).", type(exc).__name__)

    def record_error(self, exc: Exception, message: str | None = None) -> None:
        """Record an error state on the observation without exposing secrets."""
        self._error_recorded = True
        if self._observation is None:
            return
        err_msg = message or str(exc) or type(exc).__name__
        self.update(
            level="ERROR",
            status_message=err_msg,
            metadata={
                "status": "error",
                "error_type": type(exc).__name__,
            },
        )


class LangfuseManager:
    """Manages safe initialization, access, flushing, and shutdown of Langfuse."""

    def __init__(self) -> None:
        self._client: Langfuse | None = None
        self._enabled: bool = False

    @property
    def is_enabled(self) -> bool:
        """Return True when Langfuse tracing is initialized and active."""
        return self._enabled and self._client is not None

    @property
    def client(self) -> Langfuse | None:
        """Return the active Langfuse client instance, or None when disabled."""
        return self._client

    def initialize(self, settings: Settings) -> bool:
        """Initialize Langfuse safely from settings; disable gracefully if unconfigured."""
        if not (
            _is_configured_value(settings.langfuse_public_key)
            and _is_configured_value(settings.langfuse_secret_key)
        ):
            self._client = None
            self._enabled = False
            logger.info("Langfuse tracing disabled: credentials are not configured.")
            return False

        host = (settings.langfuse_host or "").strip() or "https://cloud.langfuse.com"
        try:
            self._client = Langfuse(
                public_key=settings.langfuse_public_key.strip(),  # type: ignore[union-attr]
                secret_key=settings.langfuse_secret_key.strip(),  # type: ignore[union-attr]
                host=host,
                environment=settings.app_env,
                release=settings.app_version,
            )
            self._enabled = True
            logger.info("Langfuse observability initialized (host=%s).", host)
            return True
        except Exception as exc:
            self._client = None
            self._enabled = False
            logger.warning(
                "Failed to initialize Langfuse observability (%s); tracing disabled.",
                type(exc).__name__,
            )
            return False

    def flush(self) -> None:
        """Flush buffered Langfuse events safely."""
        if self._client is None:
            return
        try:
            self._client.flush()
        except Exception as exc:
            logger.warning("Failed to flush Langfuse events (%s).", type(exc).__name__)

    def shutdown(self) -> None:
        """Flush and shut down the Langfuse client safely."""
        if self._client is None:
            self._enabled = False
            return
        try:
            self._client.flush()
            self._client.shutdown()
        except Exception as exc:
            logger.warning("Failed to shut down Langfuse client (%s).", type(exc).__name__)
        finally:
            self._client = None
            self._enabled = False


langfuse_manager = LangfuseManager()


@contextmanager
def trace_operation(
    name: str,
    *,
    as_type: str = "span",
    trace_name: str | None = None,
    user_id: str | None = None,
    input_data: Any | None = None,
    metadata: dict[str, Any] | None = None,
    model: str | None = None,
    model_parameters: dict[str, Any] | None = None,
    tags: list[str] | None = None,
) -> Iterator[ObservationHandle]:
    """Context manager creating a Langfuse observation when enabled, or a no-op handle."""
    client = langfuse_manager.client
    if not langfuse_manager.is_enabled or client is None:
        yield ObservationHandle(None)
        return

    obs_kwargs: dict[str, Any] = {
        "name": name,
        "as_type": as_type,
    }
    if input_data is not None:
        obs_kwargs["input"] = sanitize_for_observability(input_data)
    if metadata is not None:
        obs_kwargs["metadata"] = sanitize_for_observability(metadata)
    if model is not None:
        obs_kwargs["model"] = model
    if model_parameters is not None:
        obs_kwargs["model_parameters"] = model_parameters

    try:
        obs_cm = client.start_as_current_observation(**obs_kwargs)
    except Exception as exc:
        logger.debug("Failed to start Langfuse observation '%s' (%s).", name, type(exc).__name__)
        yield ObservationHandle(None)
        return

    with obs_cm as observation:
        handle = ObservationHandle(observation)
        attr_kwargs: dict[str, Any] = {}
        if user_id:
            attr_kwargs["user_id"] = user_id
        if trace_name:
            attr_kwargs["trace_name"] = trace_name
        if tags:
            attr_kwargs["tags"] = tags

        try:
            if attr_kwargs:
                with propagate_attributes(**attr_kwargs):
                    yield handle
            else:
                yield handle
        except Exception as exc:
            if not handle._error_recorded:
                handle.record_error(exc)
            raise
        else:
            if not handle._error_recorded:
                handle.update(metadata={"status": "success"})
