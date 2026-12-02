"""Unit tests for incoming telemetry Pydantic validation."""

from datetime import timezone
import math

from pydantic import ValidationError
import pytest

from app.schemas import TelemetryIn


def _valid_wifi_payload(**overrides) -> dict:
    base = {
        "bin_id": "BIN_01",
        "packet_id": 4,
        "uptime_ms": 40148,
        "distance_cm": 13.41,
        "fill_percent": 73.86,
        "temperature_c": 26.70,
        "humidity": 60.20,
        "mq_type": "MQ",
        "gas_raw": 730,
    }
    base.update(overrides)
    return base


def _valid_lora_payload(**overrides) -> dict:
    base = {
        "bin_id": "BIN_02",
        "packet_id": 5,
        "uptime_ms": 50148,
        "distance_cm": 6.45,
        "fill_percent": 93.20,
        "temperature_c": 27.10,
        "humidity": 56.60,
        "mq_type": "MQ135",
        "gas_raw": 2603,
        "transport": "lora",
        "gateway_id": "GW_01",
        "gateway_packet_id": 12,
        "rssi_dbm": -45,
        "snr_db": 9.50,
        "received_at": "2026-12-02T21:45:00+00:00",
    }
    base.update(overrides)
    return base


def test_wifi_payload_validation_and_transport_inference() -> None:
    model = TelemetryIn.model_validate(_valid_wifi_payload())
    assert model.bin_id == "BIN_01"
    assert model.transport == "wifi"
    assert model.mq_type == "MQ"
    assert model.received_at is not None
    assert model.received_at.tzinfo == timezone.utc


def test_lora_payload_validation() -> None:
    model = TelemetryIn.model_validate(_valid_lora_payload())
    assert model.bin_id == "BIN_02"
    assert model.transport == "lora"
    assert model.gateway_id == "GW_01"
    assert model.gateway_packet_id == 12
    assert model.rssi_dbm == -45.0
    assert model.snr_db == 9.50
    assert model.mq_type == "MQ135"


def test_null_ultrasonic_readings_preserved() -> None:
    model = TelemetryIn.model_validate(
        _valid_wifi_payload(distance_cm=None, fill_percent=None)
    )
    assert model.distance_cm is None
    assert model.fill_percent is None


@pytest.mark.parametrize("missing_field", ["bin_id", "packet_id", "uptime_ms", "mq_type", "gas_raw"])
def test_missing_required_fields_rejected(missing_field: str) -> None:
    payload = _valid_wifi_payload()
    del payload[missing_field]
    with pytest.raises(ValidationError):
        TelemetryIn.model_validate(payload)


@pytest.mark.parametrize(
    "overrides",
    [
        {"bin_id": ""},
        {"bin_id": "BIN 01"},
        {"packet_id": -1},
        {"uptime_ms": -5},
        {"distance_cm": 1.9},
        {"distance_cm": 400.1},
        {"fill_percent": -0.1},
        {"fill_percent": 100.1},
        {"humidity": -1.0},
        {"humidity": 100.5},
        {"gas_raw": -1},
        {"gas_raw": 4096},
        {"transport": "bluetooth"},
    ],
)
def test_out_of_range_and_invalid_fields_rejected(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        TelemetryIn.model_validate(_valid_wifi_payload(**overrides))


@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("distance_cm", math.nan),
        ("distance_cm", math.inf),
        ("fill_percent", -math.inf),
        ("temperature_c", math.nan),
        ("humidity", math.inf),
        ("rssi_dbm", math.nan),
        ("snr_db", math.inf),
    ],
)
def test_non_finite_values_rejected(field: str, bad_value: float) -> None:
    with pytest.raises(ValidationError):
        TelemetryIn.model_validate(_valid_lora_payload(**{field: bad_value}))
