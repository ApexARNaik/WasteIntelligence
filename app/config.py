"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings for the Smart Waste Intelligence backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="Waste Intelligence")
    app_env: Literal["development", "testing", "production"] = Field(
        default="development"
    )
    app_version: str = Field(default="0.1.0")
    database_url: str = Field(default="sqlite:///./data/waste_intelligence.db")

    mqtt_enabled: bool = Field(default=True)
    mqtt_host: str = Field(default="127.0.0.1")
    mqtt_port: int = Field(default=1883, ge=1, le=65535)
    mqtt_topic: str = Field(default="waste/bins/telemetry")
    mqtt_client_id: str = Field(default="waste-backend")
    mqtt_keepalive_seconds: int = Field(default=60, ge=5, le=3600)
    mqtt_reconnect_min_delay: int = Field(default=1, ge=1, le=60)
    mqtt_reconnect_max_delay: int = Field(default=30, ge=1, le=300)

    bin_offline_timeout_seconds: int = Field(default=35, ge=1)
    overview_fill_threshold_percent: float = Field(default=80.0, ge=0.0, le=100.0)
    duplicate_window_seconds: int = Field(default=300, ge=1)
    max_query_limit: int = Field(default=500, ge=1, le=5000)

    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = Field(default="INFO")

    @field_validator("database_url")
    @classmethod
    def resolve_sqlite_path(cls, value: str) -> str:
        """Resolve relative SQLite file paths against the project root."""
        prefix = "sqlite:///"
        if not value.startswith(prefix):
            return value
        raw_path = value[len(prefix) :]
        if raw_path == ":memory:" or raw_path.startswith("file:"):
            return value
        db_path = Path(raw_path)
        if not db_path.is_absolute():
            db_path = (PROJECT_ROOT / db_path).resolve()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path.as_posix()}"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
