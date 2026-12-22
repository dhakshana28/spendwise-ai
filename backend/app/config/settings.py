"""Application configuration loaded strictly from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized settings for SpendWise AI backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "SpendWise AI"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    port: int = Field(default=8000, ge=1, le=65535)

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:8000"

    # Firebase configuration (set ONE credential source in cloud/prod)
    firebase_credentials_path: str = ""
    firebase_credentials_json: str = ""
    firebase_credentials_base64: str = ""
    firebase_project_id: str = ""
    firebase_storage_bucket: str = ""

    # Storage backend selection (production enforces "firestore")
    storage_backend: Literal["firestore", "local"] = "local"
    local_db_path: str = "./data/spendwise_local.sqlite3"

    # Security: never allow dev auth bypass in production
    allow_dev_auth: bool = False

    # Google Gemini API (server-side only)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = Field(default=25.0, gt=0, le=120)

    # Document uploads
    max_upload_size_mb: int = Field(default=15, ge=1, le=50)
    allowed_upload_extensions: str = ".pdf,.csv,.jpg,.jpeg,.png"
    temp_upload_dir: str = "./uploads"

    # Rate limiting
    rate_limit_per_minute: int = Field(default=120, ge=10, le=2000)

    # Defaults
    default_currency: str = "INR"
    default_locale: str = "en_IN"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_extensions_set(self) -> set[str]:
        return {
            ext.strip().lower()
            for ext in self.allowed_upload_extensions.split(",")
            if ext.strip()
        }

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def trained_models_dir(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent / "trained_models"

    @property
    def datasets_dir(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent / "datasets"

    @model_validator(mode="after")
    def enforce_production_security(self):
        if self.app_env == "production" and self.allow_dev_auth:
            raise ValueError("ALLOW_DEV_AUTH must be false when APP_ENV is 'production'.")
        if self.app_env == "production" and self.storage_backend != "firestore":
            raise ValueError(
                "STORAGE_BACKEND must be 'firestore' when APP_ENV is 'production' "
                "(local SQLite is strictly for development and automated testing)."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
