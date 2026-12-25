"""Unit and endpoint tests for MongoDB Atlas integration (fully mocked)."""

import logging
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ConfigurationError, ServerSelectionTimeoutError

from app.core.config import Settings, get_settings
from app.database.mongodb import MongoDBManager, get_database, mongodb_manager
from main import create_app


def _make_settings(**overrides: object) -> Settings:
    """Create isolated Settings without reading backend/.env."""
    defaults: dict[str, object] = {
        "_env_file": None,
        "mongodb_uri": "mongodb+srv://test-user:test-pass@mock.cluster.local/?retryWrites=true&w=majority",
        "mongodb_database": "triptales_test",
        "mongodb_timeout_ms": 2500,
        "mongodb_connect_timeout_ms": 2000,
        "mongodb_socket_timeout_ms": 4000,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_settings_loads_mongodb_database_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings should load MONGODB_URI, MONGODB_DATABASE, and timeout env vars."""
    monkeypatch.setenv("MONGODB_URI", "mongodb+srv://mock:mock@example.local/")
    monkeypatch.setenv("MONGODB_DATABASE", "custom_triptales_db")
    monkeypatch.setenv("MONGODB_TIMEOUT_MS", "3000")
    monkeypatch.setenv("MONGODB_CONNECT_TIMEOUT_MS", "3500")
    monkeypatch.setenv("MONGODB_SOCKET_TIMEOUT_MS", "8000")

    settings = Settings(_env_file=None)

    assert settings.mongodb_uri == "mongodb+srv://mock:mock@example.local/"
    assert settings.mongodb_database == "custom_triptales_db"
    assert settings.mongodb_timeout_ms == 3000
    assert settings.mongodb_connect_timeout_ms == 3500
    assert settings.mongodb_socket_timeout_ms == 8000


def test_settings_supports_legacy_mongodb_db_name_alias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MONGODB_DB_NAME should remain supported as a fallback alias."""
    monkeypatch.delenv("MONGODB_DATABASE", raising=False)
    monkeypatch.setenv("MONGODB_DB_NAME", "legacy_triptales_db")

    settings = Settings(_env_file=None)

    assert settings.mongodb_database == "legacy_triptales_db"


def test_connect_without_uri_skips_client_creation() -> None:
    """When MONGODB_URI is not configured, connect() should skip gracefully."""
    manager = MongoDBManager()
    settings = _make_settings(mongodb_uri=None)

    with patch("app.database.mongodb.MongoClient") as mock_client_cls:
        connected = manager.connect(settings)

    assert connected is False
    assert manager.is_configured is False
    assert manager.is_connected is False
    assert manager.client is None
    assert manager.get_database() is None
    assert manager.get_status() == "not_configured"
    mock_client_cls.assert_not_called()


def test_connect_success_passes_timeouts_and_pings() -> None:
    """connect() should pass timeout settings, run ping, and expose database."""
    manager = MongoDBManager()
    settings = _make_settings()
    mock_client = MagicMock()
    mock_db = MagicMock()
    mock_client.__getitem__.return_value = mock_db
    mock_client.admin.command.return_value = {"ok": 1}

    with patch("app.database.mongodb.MongoClient", return_value=mock_client) as mock_client_cls:
        connected = manager.connect(settings)

    assert connected is True
    assert manager.is_configured is True
    assert manager.is_connected is True
    assert manager.get_database() is mock_db
    assert manager.db_name == "triptales_test"
    mock_client_cls.assert_called_once_with(
        settings.mongodb_uri,
        serverSelectionTimeoutMS=2500,
        connectTimeoutMS=2000,
        socketTimeoutMS=4000,
    )
    mock_client.__getitem__.assert_called_once_with("triptales_test")
    mock_client.admin.command.assert_called_once_with("ping")
    assert manager.get_status() == "connected"


def test_connect_handles_ping_failure_without_crashing() -> None:
    """A ping failure should not raise during startup and should report disconnected."""
    manager = MongoDBManager()
    settings = _make_settings()
    mock_client = MagicMock()
    mock_client.admin.command.side_effect = ServerSelectionTimeoutError("timeout")

    with patch("app.database.mongodb.MongoClient", return_value=mock_client):
        connected = manager.connect(settings)

    assert connected is False
    assert manager.is_configured is True
    assert manager.is_connected is False
    assert manager.get_status() == "disconnected"


def test_connect_handles_invalid_uri_without_leaking_credentials(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Client init errors should fail safely and never log the MONGODB_URI."""
    manager = MongoDBManager()
    secret_uri = "mongodb+srv://secret-user:super-secret-pass@cluster.local/"
    settings = _make_settings(mongodb_uri=secret_uri)

    with (
        caplog.at_level(logging.ERROR),
        patch(
            "app.database.mongodb.MongoClient",
            side_effect=ConfigurationError(f"Bad URI: {secret_uri}"),
        ),
    ):
        connected = manager.connect(settings)

    assert connected is False
    assert manager.client is None
    assert manager.get_database() is None
    assert manager.get_status() == "disconnected"
    assert "super-secret-pass" not in caplog.text
    assert secret_uri not in caplog.text
    assert "ConfigurationError" in caplog.text


def test_close_and_reconnect_cleanup_previous_client() -> None:
    """Reconnecting and closing should always close the previous MongoClient."""
    manager = MongoDBManager()
    settings = _make_settings()
    first_client = MagicMock()
    second_client = MagicMock()
    first_client.admin.command.return_value = {"ok": 1}
    second_client.admin.command.return_value = {"ok": 1}

    with patch(
        "app.database.mongodb.MongoClient",
        side_effect=[first_client, second_client],
    ):
        assert manager.connect(settings) is True
        assert manager.connect(settings) is True
        first_client.close.assert_called_once()

        manager.close()
        second_client.close.assert_called_once()

    assert manager.client is None
    assert manager.get_database() is None
    assert manager.is_configured is False
    assert manager.is_connected is False
    assert manager.get_status() == "not_configured"


def test_health_endpoint_reports_connected_when_mocked_ping_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /health should report ok/connected when Atlas ping succeeds."""
    settings = _make_settings()
    mock_client = MagicMock()
    mock_db = MagicMock()
    mock_client.__getitem__.return_value = mock_db
    mock_client.admin.command.return_value = {"ok": 1}

    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)

    try:
        with patch("app.database.mongodb.MongoClient", return_value=mock_client):
            app = create_app()
            app.dependency_overrides[get_settings] = lambda: settings
            with TestClient(app) as test_client:
                assert get_database() is mock_db
                response = test_client.get("/health")
    finally:
        mongodb_manager.close()
        get_settings.cache_clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    mock_client.close.assert_called_once()


def test_health_endpoint_reports_degraded_when_mocked_ping_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /health should report degraded/disconnected when Atlas ping fails."""
    settings = _make_settings()
    mock_client = MagicMock()
    mock_client.admin.command.side_effect = ServerSelectionTimeoutError("unreachable")

    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)

    try:
        with patch("app.database.mongodb.MongoClient", return_value=mock_client):
            app = create_app()
            app.dependency_overrides[get_settings] = lambda: settings
            with TestClient(app) as test_client:
                response = test_client.get("/health")
    finally:
        mongodb_manager.close()
        get_settings.cache_clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "disconnected"
    mock_client.close.assert_called_once()


def test_lifespan_connects_and_closes_mongodb(monkeypatch: pytest.MonkeyPatch) -> None:
    """FastAPI lifespan should invoke mongodb_manager.connect and close."""
    settings = _make_settings(mongodb_uri=None)
    get_settings.cache_clear()
    monkeypatch.setattr("main.get_settings", lambda: settings)

    with (
        patch.object(mongodb_manager, "connect") as mock_connect,
        patch.object(mongodb_manager, "close") as mock_close,
    ):
        app = create_app()
        with TestClient(app):
            mock_connect.assert_called_once_with(settings)
            mock_close.assert_not_called()
        mock_close.assert_called_once()

    get_settings.cache_clear()
