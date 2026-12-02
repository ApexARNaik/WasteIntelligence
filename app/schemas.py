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
    def ensure_received_at_present(self) -> "TelemetryIn":
        if self.received_at is None:
            self.received_at = datetime.now(timezone.utc)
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


class BinSummary(BaseModel):
    """Bin status and latest sensor values for list endpoints."""

    bin_id: str
    name: str
    location: str | None
    is_physical: bool
    status: Literal["online", "offline"]
    mq_type: str | None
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
    empty_distance_cm: float | None
    full_distance_cm: float | None
    last_transport: Literal["wifi", "lora"] | None
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime
    latest_telemetry: TelemetryOut | None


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
