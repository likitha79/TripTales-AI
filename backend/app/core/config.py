"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """TripTales AI backend settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "TripTales AI API"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # Comma-separated list of allowed origins for CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # MongoDB settings (optional during initial startup)
    mongodb_uri: str | None = None
    mongodb_db_name: str = "triptales_ai"
    mongodb_timeout_ms: int = 5000

    # Future integration placeholders (not actively used yet)
    groq_api_key: str | None = None
    huggingface_api_token: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
