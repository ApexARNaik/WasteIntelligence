"""Tests for sensor calibration, MQ confirmation, DB migration, and Stage 4 fixes."""

from datetime import datetime, timezone
import sqlite3

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.database import create_db_engine, create_session_factory, init_db
from app.models import Bin, Telemetry
from app.schemas import TelemetryIn
from app.services.calibration import (
    compute_baseline_from_readings,
    compute_gas_relative_percent,
    is_confirmed_mq_type,
    save_bin_calibration,
)
from app.services.ingestion import ingest_telemetry


def test_mq_identifier_confirmation() -> None:
    assert is_confirmed_mq_type("MQ") is False
    assert is_confirmed_mq_type("mq") is False
    assert is_confirmed_mq_type("") is False
    assert is_confirmed_mq_type(None) is False
    assert is_confirmed_mq_type("MQ135") is True
    assert is_confirmed_mq_type("MQ2") is True


def test_baseline_normalization_directions_and_missing(db_session: Session) -> None:
    # Missing calibration returns None
    assert compute_gas_relative_percent(800, None) is None

    baseline = compute_baseline_from_readings([500, 520, 500, 510, 490])
    assert baseline == 500.0

    cal_pos = save_bin_calibration(
        db_session,
        "BIN_01",
        mq_type="MQ2",
        baseline_adc=baseline,
        direction=1,
    )
    assert cal_pos.mq_type_confirmed is True
    assert compute_gas_relative_percent(600, cal_pos) == 20.0
    assert compute_gas_relative_percent(500, cal_pos) == 0.0

    cal_neg = save_bin_calibration(
        db_session,
        "BIN_02",
        mq_type="MQ135",
        baseline_adc=1000.0,
        direction=-1,
    )
    assert compute_gas_relative_percent(800, cal_neg) == 20.0


def test_invalid_calibration_rejected(db_session: Session) -> None:
    with pytest.raises(ValueError):
        compute_baseline_from_readings([])
    with pytest.raises(ValueError):
        compute_baseline_from_readings([0])
    with pytest.raises(ValueError):
        save_bin_calibration(db_session, "BIN_01", baseline_adc=500.0, direction=2)
    with pytest.raises(ValueError):
        save_bin_calibration(db_session, "BIN_01", baseline_adc=-10.0, direction=1)


def test_safe_database_migration_preserves_existing_records(tmp_path) -> None:
    db_path = tmp_path / "legacy_stage4.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE bins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bin_id VARCHAR(64) NOT NULL UNIQUE,
            name VARCHAR(128) NOT NULL,
            location VARCHAR(256),
            is_physical BOOLEAN NOT NULL,
            mq_type VARCHAR(32),
            empty_distance_cm FLOAT,
            full_distance_cm FLOAT,
            last_seen_at DATETIME,
            last_transport VARCHAR(16),
            latest_telemetry_id INTEGER,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bin_id VARCHAR(64) NOT NULL,
            packet_id INTEGER NOT NULL,
            uptime_ms INTEGER NOT NULL,
            distance_cm FLOAT,
            fill_percent FLOAT,
            temperature_c FLOAT,
            humidity FLOAT,
            mq_type VARCHAR(32) NOT NULL,
            gas_raw INTEGER NOT NULL,
            transport VARCHAR(16) NOT NULL,
            gateway_id VARCHAR(64),
            gateway_packet_id INTEGER,
            rssi_dbm FLOAT,
            snr_db FLOAT,
            received_at DATETIME NOT NULL,
            ingested_at DATETIME NOT NULL,
            payload_hash VARCHAR(64) NOT NULL
        );
        INSERT INTO bins (bin_id, name, is_physical, mq_type, created_at, updated_at)
        VALUES ('BIN_01', 'Physical Bin 01', 1, 'MQ', '2026-12-01T00:00:00', '2026-12-01T00:00:00');
        INSERT INTO telemetry (
            bin_id, packet_id, uptime_ms, distance_cm, fill_percent, temperature_c,
            humidity, mq_type, gas_raw, transport, received_at, ingested_at, payload_hash
        ) VALUES (
            'BIN_01', 7, 10000, 14.0, 72.0, 26.0, 60.0, 'MQ', 700, 'wifi',
            '2026-12-01T00:00:00', '2026-12-01T00:00:00', 'abc123'
        );
        """
    )
    conn.commit()
    conn.close()

    eng = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    sf = create_session_factory(eng)
    try:
        init_db(eng, sf)
        with sf() as session:
            rows = session.query(Telemetry).all()
            assert len(rows) == 1
            assert rows[0].packet_id == 7
            assert rows[0].is_synthetic is False
            assert rows[0].data_provenance == "unknown"
            assert rows[0].mq_type_confirmed is False
            assert rows[0].calibration_applied is False
            bins = session.query(Bin).order_by(Bin.bin_id).all()
            assert [b.bin_id for b in bins] == ["BIN_01", "BIN_02"]
    finally:
        eng.dispose()


def test_synthetic_telemetry_does_not_contaminate_physical_bin_state(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "distance_cm": 12.0,
                    "fill_percent": 75.0,
                    "temperature_c": 26.0,
                    "humidity": 60.0,
                    "mq_type": "MQ",
                    "gas_raw": 750,
                    "is_synthetic": True,
                }
            ),
        )
        bin_row = session.query(Bin).filter(Bin.bin_id == "BIN_01").one()
        assert bin_row.last_seen_at is None
        assert bin_row.latest_telemetry_id is None

    # Default telemetry API excludes synthetic records
    r_default = client.get("/api/telemetry")
    assert r_default.status_code == 200
    assert r_default.json()["total"] == 0

    r_incl = client.get("/api/telemetry", params={"include_synthetic": True})
    assert r_incl.status_code == 200
    assert r_incl.json()["total"] == 1


def test_mixed_naive_and_aware_date_filters_in_routes(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "mq_type": "MQ135",
                    "gas_raw": 600,
                }
            ),
            now=datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc),
        )

    # Naive start + aware end should not raise TypeError
    r1 = client.get(
        "/api/telemetry",
        params={"start": "2026-12-02T00:00:00", "end": "2026-12-03T00:00:00Z"},
    )
    assert r1.status_code == 200
    assert r1.json()["total"] == 1

    r2 = client.get(
        "/api/bins/BIN_01/history",
        params={"start": "2026-12-02T00:00:00", "end": "2026-12-03T00:00:00Z"},
    )
    assert r2.status_code == 200
    assert r2.json()["total"] == 1


def test_sensor_model_compatibility_enforced(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        save_bin_calibration(
            session, "BIN_01", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        # Telemetry reports different MQ model (MQ2 != MQ135)
        res = ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "fill_percent": 70.0,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ2",
                    "gas_raw": 800,
                }
            ),
            now=now,
        )
        row = session.get(Telemetry, res.telemetry_id)
        assert row.calibration_applied is False
        assert row.gas_relative_percent is None

    r_risk = client.get("/api/bins/BIN_01/risk")
    assert r_risk.status_code == 200
    assert r_risk.json()["risk_level"] == "UNKNOWN"
    assert r_risk.json()["calibration_available"] is False

    r_prio = client.get("/api/bins/BIN_01/priority")
    assert r_prio.status_code == 200
    assert r_prio.json()["priority_level"] == "UNAVAILABLE"


def test_synthetic_packet_does_not_suppress_real_packet_duplicate(
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(timezone.utc)
    base_pkt = {
        "bin_id": "BIN_01",
        "packet_id": 10,
        "uptime_ms": 50000,
        "distance_cm": 12.0,
        "fill_percent": 75.0,
        "temperature_c": 26.0,
        "humidity": 60.0,
        "mq_type": "MQ135",
        "gas_raw": 700,
    }
    with session_factory() as session:
        r_syn = ingest_telemetry(
            session,
            TelemetryIn.model_validate({**base_pkt, "is_synthetic": True}),
            now=now,
        )
        r_real = ingest_telemetry(
            session,
            TelemetryIn.model_validate({**base_pkt, "is_synthetic": False}),
            now=now,
        )
        assert r_syn.status == "inserted"
        assert r_real.status == "inserted"
        assert r_syn.telemetry_id != r_real.telemetry_id
