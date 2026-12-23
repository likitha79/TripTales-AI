"""Tests for the foundational backend endpoints."""

from fastapi.testclient import TestClient


def test_root_endpoint(client: TestClient) -> None:
    """GET / should return API metadata and running status."""
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "TripTales AI API"
    assert payload["version"] == "0.1.0"
    assert payload["status"] == "running"
    assert payload["docs_url"] == "/docs"


def test_health_endpoint(client: TestClient) -> None:
    """GET /health should succeed without requiring database credentials."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "TripTales AI API"
    assert payload["version"] == "0.1.0"
    assert payload["environment"] == "development"
    assert payload["database"] == "not_configured"


def test_cors_allows_configured_frontend_origin(client: TestClient) -> None:
    """CORS headers should allow the default Vite frontend origin."""
    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_not_found_uses_standard_error_format(client: TestClient) -> None:
    """Unknown routes should return a structured JSON 404 response."""
    response = client.get("/nonexistent-endpoint")

    assert response.status_code == 404
    payload = response.json()
    assert payload["detail"] == "Not Found"
    assert payload["status_code"] == 404
