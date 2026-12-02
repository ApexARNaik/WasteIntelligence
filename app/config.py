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


class RoadNodeConfig(BaseModel):
    """Virtual road network node."""

    x: float
    y: float
    label: str


class DepotConfig(BaseModel):
    """Virtual depot location."""

    node_id: str
    name: str
    x: float
    y: float


class RoadNetworkConfig(BaseModel):
    """Connected graph of virtual intersections and road segments."""

    nodes: dict[str, RoadNodeConfig]
    edges: list[tuple[str, str]]


class PhysicalLocationConfig(BaseModel):
    """Virtual map placement for physical bins."""

    sector: str
    node_id: str
    x: float
    y: float


class SimulatedBinInitConfig(BaseModel):
    """Initial seeded configuration for a simulated bin."""

    bin_id: str
    name: str
    sector: str
    node_id: str
    x: float
    y: float
    initial_fill: float = Field(ge=0.0, le=100.0)
    initial_gas_rel: float = Field(ge=-50.0, le=200.0)
    initial_temp_c: float = Field(ge=0.0, le=60.0)
    initial_humidity: float = Field(ge=0.0, le=100.0)


class TruckInitConfig(BaseModel):
    """Initial truck descriptor."""

    truck_id: str
    name: str


class SimulationConfig(BaseModel):
    """Validated configuration for city layout, simulated bins, and trucks."""

    seed: int = 42
    tick_interval_seconds: float = Field(default=1.0, gt=0.0)
    default_speed: float = Field(default=1.0, gt=0.0, le=20.0)
    auto_dispatch: bool = True
    truck_speed_units_per_sec: float = Field(default=95.0, gt=0.0)
    truck_capacity: float = Field(default=200.0, gt=0.0)
    depot_return_load_ratio: float = Field(default=0.85, gt=0.0, le=1.0)
    fill_increment_range: tuple[float, float] = (0.8, 2.2)
    gas_delta_range: tuple[float, float] = (-1.5, 3.2)
    temp_range_c: tuple[float, float] = (23.0, 37.5)
    humidity_range: tuple[float, float] = (45.0, 88.0)
    depot: DepotConfig
    road_network: RoadNetworkConfig
    physical_bin_locations: dict[str, PhysicalLocationConfig]
    simulated_bins: list[SimulatedBinInitConfig]
    trucks: list[TruckInitConfig]


def load_simulation_config(path: str | Path | None = None) -> SimulationConfig:
    """Load and validate simulation.yaml."""
    target = resolve_project_path(path or get_settings().simulation_config_path)
    with target.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return SimulationConfig.model_validate(raw)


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
    simulation_config_path: str = Field(default="configs/simulation.yaml")
    simulation_autostart: bool = Field(default=False)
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
