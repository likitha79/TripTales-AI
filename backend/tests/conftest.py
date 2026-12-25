"""Pytest configuration and shared fixtures."""

import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings  # noqa: E402
from app.database.mongodb import mongodb_manager  # noqa: E402
from main import create_app  # noqa: E402


@pytest.fixture
def test_settings() -> Settings:
    """Isolated settings that never read backend/.env or connect to Atlas."""
    return Settings(_env_file=None, mongodb_uri=None)


@pytest.fixture
def client(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings
) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient isolated from real .env credentials."""
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: test_settings)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        mongodb_manager.close()
        get_settings.cache_clear()
