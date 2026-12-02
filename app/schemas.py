"""Pydantic v2 schemas for telemetry validation and REST API responses."""

import math
import re
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BIN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _reject_bool_int(value: Any, field_name: str) -> Any:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer, not a boolean")
    return value


def _check_finite(value: float | None, field_name: str) -> float | None:
    if value is None:
        return None
    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be a finite number")
    return value


class TelemetryIn(BaseModel):
    """Normalized incoming telemetry schema for both Wi-Fi and LoRa payloads."""

    model_config = ConfigDict(
        extra="ignore",
        allow_inf_nan=False,
        str_strip_whitespace=True,
    )

    bin_id: str = Field(..., min_length=1, max_length=64)
    packet_id: int = Field(..., ge=0)
    uptime_ms: int = Field(..., ge=0)
    distance_cm: float | None = Field(default=None, ge=2.0, le=400.0)
    fill_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    temperature_c: float | None = Field(default=None, ge=-40.0, le=85.0)
    humidity: float | None = Field(default=None, ge=0.0, le=100.0)
    mq_type: str = Field(..., min_length=1, max_length=32)
    gas_raw: int = Field(..., ge=0, le=4095)

    transport: Literal["wifi", "lora"] = Field(default="wifi")
    gateway_id: str | None = Field(default=None, max_length=64)
    gateway_packet_id: int | None = Field(default=None, ge=0)
    rssi_dbm: float | None = Field(default=None)
    snr_db: float | None = Field(default=None)
    received_at: datetime | None = Field(default=None)
    is_synthetic: bool = Field(default=False)
    data_provenance: Literal["real", "synthetic", "unknown"] | None = Field(default=None)

    @field_validator("bin_id")
    @classmethod
    def validate_bin_id(cls, value: str) -> str:
        if not BIN_ID_PATTERN.match(value):
            raise ValueError(
                "bin_id must start with an alphanumeric character and contain only letters, digits, '_' or '-'"
            )
        return value

    @field_validator("packet_id", "uptime_ms", "gas_raw", "gateway_packet_id", mode="before")
    @classmethod
    def reject_booleans_for_ints(cls, value: Any, info) -> Any:
        if value is not None:
            _reject_bool_int(value, info.field_name)
        return value

    @field_validator(
        "distance_cm",
        "fill_percent",
        "temperature_c",
        "humidity",
        "rssi_dbm",
        "snr_db",
        mode="before",
    )
    @classmethod
    def reject_booleans_and_non_finite(cls, value: Any, info) -> Any:
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be numeric, not a boolean")
        if isinstance(value, (int, float)):
            _check_finite(float(value), info.field_name)
        return value

    @field_validator("transport", mode="before")
    @classmethod
    def default_transport_when_missing(cls, value: Any) -> str:
        if value is None:
            return "wifi"
        return value

    @field_validator("received_at", mode="after")
    @classmethod
    def normalize_received_at(cls, value: datetime | None) -> datetime:
        if value is None:
            return datetime.now(timezone.utc)
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def ensure_received_at_and_provenance(self) -> "TelemetryIn":
        if self.received_at is None:
            self.received_at = datetime.now(timezone.utc)
        if self.is_synthetic:
            self.data_provenance = "synthetic"
        elif self.data_provenance is None:
            self.data_provenance = "real"
        elif self.data_provenance == "synthetic":
            self.is_synthetic = True
        return self


class TelemetryOut(BaseModel):
    """Serialized telemetry record returned by API endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    bin_id: str
    packet_id: int
    uptime_ms: int
    distance_cm: float | None
    fill_percent: float | None
    temperature_c: float | None
    humidity: float | None
    mq_type: str
    gas_raw: int
    transport: Literal["wifi", "lora"]
    gateway_id: str | None
    gateway_packet_id: int | None
    rssi_dbm: float | None
    snr_db: float | None
    received_at: datetime
    ingested_at: datetime
    payload_hash: str
    is_synthetic: bool = False
    data_provenance: Literal["real", "synthetic", "unknown"] = "unknown"
    mq_type_confirmed: bool = False
    calibration_applied: bool = False
    calibration_mq_type: str | None = None
    calibration_baseline_adc: float | None = None
    gas_relative_percent: float | None = None
    risk_level: str | None = None
    priority_score: float | None = None


class RiskAssessmentOut(BaseModel):
    """Deterministic threshold-based decomposition risk assessment."""

    bin_id: str
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"]
    gas_severity: int | None
    temperature_severity: int | None
    humidity_severity: int | None
    gas_relative_percent: float | None
    mq_type: str | None
    mq_type_confirmed: bool
    calibration_available: bool
    reasons: list[str]
    config_version: str
    evaluated_at: datetime
    is_stale: bool = False
    ml_prediction: str | None = None
    ml_model_type: str | None = None
    disclaimer: str = (
        "Experimental prototype classification; does not measure verified biological "
        "decomposition or occupational exposure limits."
    )


class PriorityScoreOut(BaseModel):
    """Weighted collection priority score and classification."""

    bin_id: str
    priority_level: Literal["LOW", "MEDIUM", "HIGH", "UNAVAILABLE"]
    priority_score: float | None
    is_complete: bool
    is_offline: bool
    is_stale: bool
    fill_score: float | None
    gas_score: float | None
    temperature_score: float | None
    humidity_score: float | None
    missing_fields: list[str]
    config_version: str
    evaluated_at: datetime


class AlertOut(BaseModel):
    """Persistent rule-based alert representation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    bin_id: str
    alert_type: str
    severity: Literal["LOW", "MEDIUM", "HIGH"]
    message: str
    observed_value: float | None
    threshold_value: float | None
    status: Literal["active", "resolved"]
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class BinCalibrationOut(BaseModel):
    """Per-bin calibration state."""

    model_config = ConfigDict(from_attributes=True)

    bin_id: str
    mq_type: str | None
    mq_type_confirmed: bool
    baseline_adc: float | None
    direction: int
    empty_distance_cm: float | None
    full_distance_cm: float | None
    calibrated_at: datetime | None
    updated_at: datetime


class CollectionPrioritiesResponse(BaseModel):
    """Ranked physical bins by descending collection priority score."""

    ranked_bins: list[PriorityScoreOut]
    offline_bins: list[PriorityScoreOut]
    unavailable_bins: list[PriorityScoreOut]
    evaluated_at: datetime


class RiskStatsResponse(BaseModel):
    """Live risk distribution across online physical bins, with offline bins reported separately."""

    total_physical_bins: int
    online_bins: int = 0
    offline_bins: int = 0
    low_risk_bins: int
    medium_risk_bins: int
    high_risk_bins: int
    unknown_risk_bins: int
    active_alerts_count: int
    config_version: str


class MLStatusResponse(BaseModel):
    """Availability and metadata for supplementary ML models."""

    real_models_available: bool
    demo_models_available: bool
    active_model_scope: Literal["real", "demo", "none"]
    available_models: list[str]
    metrics_summary: dict[str, Any] | None = None
    limitation_note: str = (
        "ML models are trained against threshold-derived labels and measure agreement "
        "with prototype threshold rules, not real-world biological decomposition accuracy."
    )


class BinSummary(BaseModel):
    """Bin status and latest sensor values for list endpoints."""

    bin_id: str
    name: str
    location: str | None
    is_physical: bool
    status: Literal["online", "offline"]
    mq_type: str | None
    mq_type_confirmed: bool = False
    latest_fill_percent: float | None
    latest_gas_raw: int | None
    latest_temperature_c: float | None
    latest_humidity: float | None
    last_transport: Literal["wifi", "lora"] | None
    last_seen_at: datetime | None


class BinDetailResponse(BaseModel):
    """Detailed bin configuration and latest telemetry."""

    bin_id: str
    name: str
    location: str | None
    is_physical: bool
    status: Literal["online", "offline"]
    mq_type: str | None
    mq_type_confirmed: bool = False
    empty_distance_cm: float | None
    full_distance_cm: float | None
    last_transport: Literal["wifi", "lora"] | None
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime
    latest_telemetry: TelemetryOut | None
    risk: RiskAssessmentOut | None = None
    priority: PriorityScoreOut | None = None


class LatestTelemetryResponse(BaseModel):
    """Consistent response for a bin's latest telemetry endpoint."""

    bin_id: str
    has_telemetry: bool
    telemetry: TelemetryOut | None


class PaginatedTelemetryResponse(BaseModel):
    """Paginated telemetry list response."""

    total: int
    limit: int
    offset: int
    items: list[TelemetryOut]


class HealthResponse(BaseModel):
    """Service health and connectivity status."""

    status: Literal["ok", "degraded"]
    database_connected: bool
    mqtt_connected: bool
    mqtt_enabled: bool
    latest_ingested_at: datetime | None
    version: str


class BinCommunicationStats(BaseModel):
    """Per-bin communication breakdown."""

    bin_id: str
    total_packets: int
    wifi_packets: int
    lora_packets: int
    latest_transport: Literal["wifi", "lora"] | None
    last_seen_at: datetime | None


class CommunicationStatsResponse(BaseModel):
    """Overall and per-bin communication statistics."""

    total_received_packets: int
    wifi_packets: int
    lora_packets: int
    average_lora_rssi_dbm: float | None
    average_lora_snr_db: float | None
    last_successful_communication_at: datetime | None
    per_bin: list[BinCommunicationStats]


class OverviewStatsResponse(BaseModel):
    """Descriptive fleet overview statistics."""

    total_physical_bins: int
    online_bins: int
    offline_bins: int
    average_fill_percent: float | None
    fill_threshold_percent: float
    bins_above_fill_threshold: int
    total_telemetry_records: int


class RouteWaypoint(BaseModel):
    """Virtual road node waypoint along a truck route."""

    node_id: str
    x: float
    y: float


class SimulatedBinOut(BaseModel):
    """Simulated digital twin bin state."""

    model_config = ConfigDict(from_attributes=True)

    bin_id: str
    name: str
    sector: str
    node_id: str
    x: float
    y: float
    fill_percent: float
    gas_relative_percent: float
    temperature_c: float
    humidity: float
    risk_level: Literal["LOW", "MEDIUM", "HIGH"]
    priority_score: float
    priority_level: Literal["LOW", "MEDIUM", "HIGH"]
    simulation_status: str
    last_collection_at: datetime | None
    updated_at: datetime
    is_simulated: bool = True


class SimulatedBinUpdateIn(BaseModel):
    """Validated manual adjustment for a simulated bin."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    fill_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    gas_relative_percent: float | None = Field(default=None, ge=-50.0, le=200.0)
    temperature_c: float | None = Field(default=None, ge=0.0, le=60.0)
    humidity: float | None = Field(default=None, ge=0.0, le=100.0)
    trigger_high_risk: bool = False


class SimulatedAlertOut(BaseModel):
    """Alert generated for a simulated bin."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    bin_id: str
    alert_type: str
    severity: Literal["LOW", "MEDIUM", "HIGH"]
    message: str
    observed_value: float | None
    threshold_value: float | None
    status: Literal["active", "resolved"]
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    is_simulated: bool = True


class SimulatedTruckOut(BaseModel):
    """Simulated truck state and active route."""

    truck_id: str
    name: str
    x: float
    y: float
    current_node_id: str
    capacity: float
    current_load: float
    state: Literal[
        "IDLE",
        "DISPATCHED",
        "EN_ROUTE",
        "COLLECTING",
        "AWAITING_MANUAL_COLLECTION",
        "RETURNING",
        "UNLOADING",
    ]
    assigned_bin_id: str | None
    assigned_event_id: int | None
    route: list[RouteWaypoint]
    route_index: int
    collection_count: int
    updated_at: datetime
    is_simulated: bool = True


class CollectionEventOut(BaseModel):
    """Collection event history record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    bin_id: str
    truck_id: str
    bin_type: Literal["physical", "simulated"]
    dispatch_at: datetime
    arrival_at: datetime | None
    completion_at: datetime | None
    fill_before: float | None
    fill_after: float | None
    status: str
    completion_method: str | None
    notes: str | None


class SimulationSettingsUpdateIn(BaseModel):
    """Validated simulation control update."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    speed: float | None = Field(default=None, ge=0.25, le=10.0)
    auto_dispatch: bool | None = None


class DispatchRequestIn(BaseModel):
    """Optional manual dispatch target."""

    model_config = ConfigDict(extra="forbid")

    bin_id: str | None = Field(default=None, min_length=1, max_length=64)
    truck_id: str | None = Field(default=None, min_length=1, max_length=64)


class CollectionConfirmIn(BaseModel):
    """Optional note when confirming a physical bin collection."""

    model_config = ConfigDict(extra="forbid")

    notes: str | None = Field(default=None, max_length=512)


class UnifiedQueueItemOut(BaseModel):
    """Unified collection priority queue entry across physical and simulated bins."""

    rank: int | None
    bin_id: str
    bin_type: Literal["physical", "simulated"]
    sector: str | None
    eligible_for_dispatch: bool
    ineligible_reason: str | None
    priority_score: float | None
    priority_level: Literal["LOW", "MEDIUM", "HIGH", "UNAVAILABLE"]
    fill_percent: float | None
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"]
    status: Literal["online", "offline", "simulated"]
    assigned_truck_id: str | None
    collection_status: str


class CityNodeOut(BaseModel):
    """Virtual road node for SVG map rendering."""

    node_id: str
    x: float
    y: float
    label: str


class CityEdgeOut(BaseModel):
    """Virtual road segment connecting two nodes."""

    from_node: str
    to_node: str


class PhysicalBinMapLocationOut(BaseModel):
    """Illustrative virtual location for a physical bin."""

    bin_id: str
    sector: str
    node_id: str
    x: float
    y: float


class SimulationStateOut(BaseModel):
    """Complete snapshot of simulation engine, virtual city, bins, trucks, and alerts."""

    running: bool
    speed: float
    auto_dispatch: bool
    tick_count: int
    seed: int
    depot: CityNodeOut
    road_nodes: list[CityNodeOut]
    road_edges: list[CityEdgeOut]
    physical_locations: list[PhysicalBinMapLocationOut]
    simulated_bins: list[SimulatedBinOut]
    trucks: list[SimulatedTruckOut]
    simulated_alerts: list[SimulatedAlertOut]
    unified_queue: list[UnifiedQueueItemOut]
    active_missions_count: int
    note: str = (
        "All simulated bins, trucks, and virtual city coordinates are illustrative "
        "demonstrations and remain isolated from physical telemetry and real ML data."
    )
