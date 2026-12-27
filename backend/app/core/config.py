"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE_PATH = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """TripTales AI backend settings."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        case_sensitive=False,
        populate_by_name=True,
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
    mongodb_database: str = Field(
        default="triptales_ai",
        validation_alias=AliasChoices("MONGODB_DATABASE", "MONGODB_DB_NAME"),
    )
    mongodb_timeout_ms: int = 5000
    mongodb_connect_timeout_ms: int = 5000
    mongodb_socket_timeout_ms: int = 10000

    # JWT Authentication settings (secret must be provided via environment)
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=15, ge=1)
    jwt_refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    refresh_cookie_name: str = "triptales_refresh_token"
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    refresh_cookie_secure: bool | None = None
    refresh_cookie_path: str = "/api/auth"

    # Local media upload settings (development storage, excluded from Git)
    upload_dir: str = str(BACKEND_DIR / "uploads")
    max_photo_size_mb: int = Field(default=10, ge=1, le=100)
    max_video_size_mb: int = Field(default=100, ge=1, le=500)
    max_photos_per_upload: int = Field(default=10, ge=1, le=50)
    video_max_frames: int = Field(default=5, ge=1, le=20)

    # Cloudinary cloud media storage (configured via environment variables)
    cloudinary_cloud_name: str | None = None
    cloudinary_api_key: str | None = None
    cloudinary_api_secret: str | None = None
    cloudinary_folder: str = "triptales"

    # Groq Cloud API (Vision & Storytelling)
    groq_api_key: str | None = None
    groq_vision_model: str = "qwen/qwen3.8-27b"
    groq_story_model: str = "llama-3.3-70b-versatile"
    groq_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    # Intelligent Memory Organization settings
    organization_location_threshold_km: float = Field(default=1.0, gt=0, le=100.0)
    organization_min_album_size: int = Field(default=2, ge=1, le=20)

    # Smart Memory Highlights settings
    highlight_default_per_day: int = Field(default=3, ge=1, le=20)
    highlight_blur_variance_reference: float = Field(default=300.0, gt=0)
    highlight_resolution_megapixels_reference: float = Field(default=4.0, gt=0)
    highlight_quality_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    highlight_importance_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    highlight_diversity_weight: float = Field(default=0.20, ge=0.0, le=1.0)
    highlight_metadata_weight: float = Field(default=0.10, ge=0.0, le=1.0)

    # Interactive Travel Map settings
    map_location_threshold_km: float = Field(default=1.0, gt=0, le=100.0)

    # People Albums (local InsightFace + DBSCAN clustering)
    people_face_model_name: str = "buffalo_l"
    people_face_det_score_min: float = Field(default=0.55, ge=0.1, le=1.0)
    people_face_confident_det_score: float = Field(default=0.65, ge=0.1, le=1.0)
    people_face_cluster_eps: float = Field(default=0.42, ge=0.05, le=1.0)
    people_face_uncertain_eps: float = Field(default=0.58, ge=0.05, le=1.0)
    people_face_min_size_px: int = Field(default=28, ge=12, le=200)

    # HuggingFace Sentence Transformers & FAISS Vector Search
    huggingface_api_token: str | None = None
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    faiss_index_dir: str = str(BACKEND_DIR / "faiss_index")
    semantic_search_default_top_k: int = Field(default=5, ge=1, le=50)
    semantic_search_min_score: float = Field(default=0.05, ge=-1.0, le=1.0)
    auto_index_on_upload: bool = True

    # Future integration placeholders (not actively used yet)
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None

    @property
    def is_production(self) -> bool:
        """Return True when running in production environment."""
        return self.app_env.strip().lower() == "production"

    @property
    def cloudinary_enabled(self) -> bool:
        """Return True when all required Cloudinary credentials are configured."""
        return bool(
            (self.cloudinary_cloud_name or "").strip()
            and (self.cloudinary_api_key or "").strip()
            and (self.cloudinary_api_secret or "").strip()
        )

    @property
    def effective_refresh_cookie_secure(self) -> bool:
        """Use Secure cookies in production unless explicitly overridden."""
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return self.is_production

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_root_path(self) -> Path:
        """Resolved root directory for local uploaded media."""
        return Path(self.upload_dir).resolve()

    @property
    def faiss_index_root_path(self) -> Path:
        """Resolved root directory for persistent FAISS index files."""
        return Path(self.faiss_index_dir).resolve()

    @property
    def max_photo_size_bytes(self) -> int:
        """Maximum allowed photo size in bytes."""
        return self.max_photo_size_mb * 1024 * 1024

    @property
    def max_video_size_bytes(self) -> int:
        """Maximum allowed video size in bytes."""
        return self.max_video_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
