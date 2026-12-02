"""Application configuration loaded from environment variables, .env, and YAML."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ThresholdPair(BaseModel):
    """Medium and high threshold pair."""

    medium: float
    high: float

    @model_validator(mode="after")
    def validate_order(self) -> "ThresholdPair":
        if self.medium >= self.high:
            raise ValueError("medium threshold must be strictly less than high threshold")
        return self


class ThresholdsConfig(BaseModel):
    """Parameter thresholds for risk and alert evaluation."""

    fill_percent: ThresholdPair
    gas_relative_percent: ThresholdPair
    temperature_c: ThresholdPair
    humidity: ThresholdPair


class PriorityWeightsConfig(BaseModel):
    """Normalized weights for weighted collection priority scoring."""

    fill: float = Field(..., ge=0.0, le=1.0)
    gas: float = Field(..., ge=0.0, le=1.0)
    temperature: float = Field(..., ge=0.0, le=1.0)
    humidity: float = Field(..., ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_sum_to_one(self) -> "PriorityWeightsConfig":
        total = self.fill + self.gas + self.temperature + self.humidity
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"priority_weights must sum to 1.0 (got {total})")
        return self


class PriorityThresholdsConfig(BaseModel):
    """Thresholds classifying collection priority score into LOW/MEDIUM/HIGH."""

    medium: float = Field(..., ge=0.0, le=100.0)
    high: float = Field(..., ge=0.0, le=100.0)

    @model_validator(mode="after")
    def validate_order(self) -> "PriorityThresholdsConfig":
        if self.medium >= self.high:
            raise ValueError("priority medium threshold must be less than high threshold")
        return self


class AlertsConfig(BaseModel):
    """Alert persistence and hysteresis settings."""

    hysteresis_margin: float = Field(default=2.0, ge=0.0)


class RiskConfig(BaseModel):
    """Validated experimental risk, priority, and alert configuration."""

    version: str = Field(default="1.0.0", min_length=1)
    thresholds: ThresholdsConfig
    priority_weights: PriorityWeightsConfig
    priority_thresholds: PriorityThresholdsConfig
    alerts: AlertsConfig = Field(default_factory=AlertsConfig)


def resolve_project_path(path_value: str | Path) -> Path:
    """Resolve a path relative to PROJECT_ROOT if not already absolute."""
    p = Path(path_value)
    return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()


def load_risk_config(path: str | Path | None = None) -> RiskConfig:
    """Load and validate risk_config.yaml."""
    target = resolve_project_path(path or get_settings().risk_config_path)
    with target.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return RiskConfig.model_validate(raw)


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

    risk_config_path: str = Field(default="configs/risk_config.yaml")
    sensors_config_path: str = Field(default="configs/sensors.yaml")
    ml_models_dir: str = Field(default="models")
    ml_reports_dir: str = Field(default="reports/ml")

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
