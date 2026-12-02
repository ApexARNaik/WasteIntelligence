"""Unit tests for database initialization, telemetry ingestion, and deduplication."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.models import Bin, Telemetry
from app.schemas import TelemetryIn
from app.services.ingestion import UnknownBinError, ingest_raw_message, ingest_telemetry


def test_database_initialization_pragmas_and_seeded_bins(db_session: Session) -> None:
    journal_mode = db_session.execute(text("PRAGMA journal_mode;")).scalar_one()
    foreign_keys = db_session.execute(text("PRAGMA foreign_keys;")).scalar_one()
    assert str(journal_mode).lower() == "wal"
    assert foreign_keys == 1

    bins = db_session.query(Bin).order_by(Bin.bin_id).all()
    assert [b.bin_id for b in bins] == ["BIN_01", "BIN_02"]
    for b in bins:
        assert b.is_physical is True
        assert b.last_seen_at is None
        assert b.latest_telemetry_id is None


def test_telemetry_insertion_and_bin_latest_state_update(db_session: Session) -> None:
    payload = TelemetryIn.model_validate(
        {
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
    )
    now = datetime(2026, 12, 2, 22, 0, 0, tzinfo=timezone.utc)
    result = ingest_telemetry(db_session, payload, now=now)

    assert result.status == "inserted"
    assert result.telemetry_id is not None

    bin_row = db_session.query(Bin).filter(Bin.bin_id == "BIN_01").one()
    assert bin_row.last_seen_at == now
    assert bin_row.last_transport == "wifi"
    assert bin_row.latest_telemetry_id == result.telemetry_id
    assert bin_row.mq_type == "MQ"


def test_duplicate_detection_across_transports_within_window(db_session: Session) -> None:
    base_sensor = {
        "bin_id": "BIN_02",
        "packet_id": 5,
        "uptime_ms": 50148,
        "distance_cm": 6.45,
        "fill_percent": 93.20,
        "temperature_c": 27.10,
        "humidity": 56.60,
        "mq_type": "MQ135",
        "gas_raw": 2603,
    }
    t0 = datetime(2026, 12, 2, 22, 0, 0, tzinfo=timezone.utc)

    wifi_pkt = TelemetryIn.model_validate(base_sensor)
    lora_pkt = TelemetryIn.model_validate(
        {
            **base_sensor,
            "transport": "lora",
            "gateway_id": "GW_01",
            "gateway_packet_id": 12,
            "rssi_dbm": -45,
            "snr_db": 9.5,
        }
    )

    r1 = ingest_telemetry(db_session, wifi_pkt, duplicate_window_seconds=300, now=t0)
    r2 = ingest_telemetry(
        db_session,
        lora_pkt,
        duplicate_window_seconds=300,
        now=t0 + timedelta(seconds=5),
    )

    assert r1.status == "inserted"
    assert r2.status == "duplicate"
    assert db_session.query(Telemetry).count() == 1


def test_packet_id_reuse_after_node_restart_accepted(db_session: Session) -> None:
    t0 = datetime(2026, 12, 2, 22, 0, 0, tzinfo=timezone.utc)
    before_reboot = TelemetryIn.model_validate(
        {
            "bin_id": "BIN_01",
            "packet_id": 1,
            "uptime_ms": 120000,
            "distance_cm": 15.0,
            "fill_percent": 70.0,
            "temperature_c": 26.0,
            "humidity": 60.0,
            "mq_type": "MQ",
            "gas_raw": 710,
        }
    )
    after_reboot = TelemetryIn.model_validate(
        {
            "bin_id": "BIN_01",
            "packet_id": 1,
            "uptime_ms": 10042,
            "distance_cm": 15.0,
            "fill_percent": 70.0,
            "temperature_c": 26.0,
            "humidity": 60.0,
            "mq_type": "MQ",
            "gas_raw": 710,
        }
    )

    r1 = ingest_telemetry(db_session, before_reboot, now=t0)
    r2 = ingest_telemetry(db_session, after_reboot, now=t0 + timedelta(seconds=20))

    assert r1.status == "inserted"
    assert r2.status == "inserted"
    assert db_session.query(Telemetry).count() == 2


def test_unknown_bin_rejected(db_session: Session) -> None:
    payload = TelemetryIn.model_validate(
        {
            "bin_id": "BIN_99",
            "packet_id": 1,
            "uptime_ms": 1000,
            "mq_type": "MQ",
            "gas_raw": 500,
        }
    )
    with pytest.raises(UnknownBinError):
        ingest_telemetry(db_session, payload)


@pytest.mark.parametrize(
    "raw_message",
    [
        b"\xff\xfe\xfd",
        b"{not valid json",
        b"[1, 2, 3]",
        b'{"bin_id": "BIN_01", "gas_raw": 99999}',
        b'{"bin_id": "BIN_UNKNOWN", "packet_id": 1, "uptime_ms": 100, "mq_type": "MQ", "gas_raw": 100}',
    ],
)
def test_malformed_mqtt_messages_handled_safely(
    raw_message: bytes,
    session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    result = ingest_raw_message(raw_message, session_factory, test_settings)
    assert result.status == "rejected"
