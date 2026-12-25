"""Application settings, loaded only from environment variables or backend/.env."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "staging", "production"] = "development"
    # SecretStr because an Atlas URI contains the database password.
    mongodb_uri: SecretStr = SecretStr("mongodb://localhost:27017")
    mongodb_db_name: str = "invoiceproof_ai"
    jwt_secret_key: SecretStr
    jwt_access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)
    storage_root: Path = Path("storage")
    max_upload_size_mb: int = Field(default=10, ge=1, le=50)
    cors_origins: str = "http://localhost:5173"
    ai_provider: Literal["groq", "openrouter"] = "groq"
    ai_api_key: SecretStr = SecretStr("")
    ai_model: str = ""
    # Folder with eng.traineddata. Without it, scans and photos cannot be read.
    tessdata_dir: Path | None = None
    confidence_review_threshold: float = Field(default=0.75, ge=0, le=1)
    rounding_tolerance_inr: Decimal = Field(default=Decimal("1.00"), ge=0)

    @field_validator("jwt_secret_key")
    @classmethod
    def _secret_is_long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters. See .env.example.")
        return value

    @field_validator("storage_root")
    @classmethod
    def _storage_is_absolute(cls, value: Path) -> Path:
        return value if value.is_absolute() else BACKEND_DIR / value

    @field_validator("tessdata_dir", mode="before")
    @classmethod
    def _tessdata_is_absolute(cls, value: str | Path | None) -> Path | None:
        # Joining an absolute path to another one returns the absolute path.
        return BACKEND_DIR / value if value else None

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard_origin(cls, value: str) -> str:
        if "*" in value:
            raise ValueError("CORS_ORIGINS must list exact origins, not a wildcard.")
        return value

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
