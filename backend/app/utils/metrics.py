"""Prometheus metrics definitions and safe instrumentation helpers."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

logger = logging.getLogger(__name__)

# --- HTTP Metrics ---
HTTP_REQUESTS_TOTAL = Counter(
    "triptales_http_requests_total",
    "Total number of HTTP requests processed.",
    labelnames=("method", "endpoint", "status_code"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "triptales_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    labelnames=("method", "endpoint"),
)

HTTP_ACTIVE_REQUESTS = Gauge(
    "triptales_http_active_requests",
    "Number of HTTP requests currently in progress.",
    labelnames=("method",),
)

# --- Computer Vision / Image Analysis Metrics ---
IMAGE_ANALYSIS_REQUESTS_TOTAL = Counter(
    "triptales_image_analysis_requests_total",
    "Total image analysis requests by outcome.",
    labelnames=("status",),
)

IMAGE_ANALYSIS_FAILURES_TOTAL = Counter(
    "triptales_image_analysis_failures_total",
    "Total failed image analysis requests by error type.",
    labelnames=("error_type",),
)

# --- Storytelling Metrics ---
STORY_GENERATION_REQUESTS_TOTAL = Counter(
    "triptales_story_generation_requests_total",
    "Total story generation requests by operation and outcome.",
    labelnames=("operation", "status"),
)

STORY_GENERATION_FAILURES_TOTAL = Counter(
    "triptales_story_generation_failures_total",
    "Total failed story generation requests by operation and error type.",
    labelnames=("operation", "error_type"),
)

STORY_REGENERATION_REQUESTS_TOTAL = Counter(
    "triptales_story_regeneration_requests_total",
    "Total story regeneration requests by outcome.",
    labelnames=("status",),
)

# --- Embeddings & Semantic Retrieval Metrics ---
EMBEDDING_GENERATIONS_TOTAL = Counter(
    "triptales_embedding_generations_total",
    "Total embedding generation batches/texts processed by outcome.",
    labelnames=("status",),
)

FAISS_INDEXING_OPERATIONS_TOTAL = Counter(
    "triptales_faiss_indexing_operations_total",
    "Total FAISS indexing operations by operation type and outcome.",
    labelnames=("operation", "status"),
)

SEMANTIC_SEARCH_REQUESTS_TOTAL = Counter(
    "triptales_semantic_search_requests_total",
    "Total semantic search requests by outcome.",
    labelnames=("status",),
)

SEMANTIC_SEARCH_DURATION_SECONDS = Histogram(
    "triptales_semantic_search_duration_seconds",
    "Semantic search duration in seconds.",
)

SEMANTIC_SEARCH_RESULTS_COUNT = Histogram(
    "triptales_semantic_search_results_count",
    "Number of results returned by semantic search.",
    buckets=(0, 1, 2, 3, 5, 10, 20, 50),
)

# --- Groq API Metrics ---
GROQ_API_REQUEST_DURATION_SECONDS = Histogram(
    "triptales_groq_api_request_duration_seconds",
    "Groq API call duration in seconds.",
    labelnames=("operation", "model"),
)

GROQ_API_ERRORS_TOTAL = Counter(
    "triptales_groq_api_errors_total",
    "Total Groq API errors by operation and error type.",
    labelnames=("operation", "error_type"),
)

GROQ_TOKENS_TOTAL = Counter(
    "triptales_groq_tokens_total",
    "Total Groq API tokens consumed.",
    labelnames=("operation", "model", "token_type"),
)

# --- Authentication Metrics ---
LOGIN_ATTEMPTS_TOTAL = Counter(
    "triptales_login_attempts_total",
    "Total login attempts by outcome.",
    labelnames=("status",),
)

SUCCESSFUL_LOGINS_TOTAL = Counter(
    "triptales_successful_logins_total",
    "Total successful logins.",
)

FAILED_LOGINS_TOTAL = Counter(
    "triptales_failed_logins_total",
    "Total failed login attempts.",
)


def _resolve_endpoint_label(request: Request) -> str:
    """Return the matched FastAPI route template to keep label cardinality bounded."""
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if isinstance(path, str) and path:
        return path
    return "__unmatched__"


async def prometheus_http_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """FastAPI HTTP middleware recording request counts, latency, and active requests."""
    method = request.method
    start_time = time.perf_counter()

    try:
        HTTP_ACTIVE_REQUESTS.labels(method=method).inc()
    except Exception:
        logger.debug("Failed to increment active requests gauge.")

    status_code = "500"
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    finally:
        duration = max(0.0, time.perf_counter() - start_time)
        try:
            HTTP_ACTIVE_REQUESTS.labels(method=method).dec()
        except Exception:
            pass
        try:
            final_endpoint = _resolve_endpoint_label(request)
            HTTP_REQUESTS_TOTAL.labels(
                method=method,
                endpoint=final_endpoint,
                status_code=status_code,
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=method,
                endpoint=final_endpoint,
            ).observe(duration)
        except Exception:
            logger.debug("Failed to record HTTP request Prometheus metrics.")


def render_prometheus_metrics() -> Response:
    """Render all Prometheus metrics in standard exposition format."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


def record_image_analysis(status: str, error_type: str | None = None) -> None:
    """Safely record image analysis outcome and optional failure type."""
    try:
        IMAGE_ANALYSIS_REQUESTS_TOTAL.labels(status=status).inc()
        if error_type:
            IMAGE_ANALYSIS_FAILURES_TOTAL.labels(error_type=error_type).inc()
    except Exception:
        logger.debug("Failed to record image analysis metrics.")


def record_story_generation(
    operation: str,
    status: str,
    error_type: str | None = None,
) -> None:
    """Safely record story generation, daily summary, or caption outcome."""
    try:
        STORY_GENERATION_REQUESTS_TOTAL.labels(operation=operation, status=status).inc()
        if error_type:
            STORY_GENERATION_FAILURES_TOTAL.labels(
                operation=operation,
                error_type=error_type,
            ).inc()
    except Exception:
        logger.debug("Failed to record story generation metrics.")


def record_story_regeneration(status: str) -> None:
    """Safely record story regeneration outcome."""
    try:
        STORY_REGENERATION_REQUESTS_TOTAL.labels(status=status).inc()
    except Exception:
        logger.debug("Failed to record story regeneration metrics.")


def record_embedding_generation(status: str, count: int = 1) -> None:
    """Safely record embedding generation count."""
    try:
        EMBEDDING_GENERATIONS_TOTAL.labels(status=status).inc(max(1, count))
    except Exception:
        logger.debug("Failed to record embedding generation metrics.")


def record_faiss_indexing(operation: str, status: str) -> None:
    """Safely record FAISS indexing operation outcome."""
    try:
        FAISS_INDEXING_OPERATIONS_TOTAL.labels(operation=operation, status=status).inc()
    except Exception:
        logger.debug("Failed to record FAISS indexing metrics.")


def record_semantic_search(
    status: str,
    duration_seconds: float,
    result_count: int | None = None,
) -> None:
    """Safely record semantic search count, duration, and result count."""
    try:
        SEMANTIC_SEARCH_REQUESTS_TOTAL.labels(status=status).inc()
        SEMANTIC_SEARCH_DURATION_SECONDS.observe(max(0.0, duration_seconds))
        if result_count is not None:
            SEMANTIC_SEARCH_RESULTS_COUNT.observe(max(0, result_count))
    except Exception:
        logger.debug("Failed to record semantic search metrics.")


def record_groq_call(
    operation: str,
    model: str,
    duration_seconds: float,
    error_type: str | None = None,
    usage_details: dict[str, int] | None = None,
) -> None:
    """Safely record Groq API call duration, optional error, and token usage."""
    try:
        GROQ_API_REQUEST_DURATION_SECONDS.labels(
            operation=operation,
            model=model,
        ).observe(max(0.0, duration_seconds))
        if error_type:
            GROQ_API_ERRORS_TOTAL.labels(
                operation=operation,
                error_type=error_type,
            ).inc()
        if usage_details:
            for token_type in ("input", "output", "total"):
                count = usage_details.get(token_type)
                if isinstance(count, int) and count > 0:
                    GROQ_TOKENS_TOTAL.labels(
                        operation=operation,
                        model=model,
                        token_type=token_type,
                    ).inc(count)
    except Exception:
        logger.debug("Failed to record Groq API metrics.")


def record_login_attempt(status: str) -> None:
    """Safely record a login attempt outcome ('success' or 'failure')."""
    try:
        normalized = "success" if status == "success" else "failure"
        LOGIN_ATTEMPTS_TOTAL.labels(status=normalized).inc()
        if normalized == "success":
            SUCCESSFUL_LOGINS_TOTAL.inc()
        else:
            FAILED_LOGINS_TOTAL.inc()
    except Exception:
        logger.debug("Failed to record login attempt metrics.")
