"""Unit tests for bin status calculation and bin service queries."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.schemas import TelemetryIn
from app.services.bin_service import compute_bin_status, list_bins_summary
from app.services.ingestion import ingest_telemetry


def test_dynamic_online_offline_status() -> None:
    now = datetime(2026, 12, 2, 22, 0, 0, tzinfo=timezone.utc)
    assert compute_bin_status(None, 35, now=now) == "offline"
    assert compute_bin_status(now - timedelta(seconds=10), 35, now=now) == "online"
    assert compute_bin_status(now - timedelta(seconds=35), 35, now=now) == "online"
    assert compute_bin_status(now - timedelta(seconds=36), 35, now=now) == "offline"


def test_list_bins_summary_initial_and_after_ingestion(db_session: Session) -> None:
    t0 = datetime(2026, 12, 2, 22, 0, 0, tzinfo=timezone.utc)
    initial = list_bins_summary(db_session, offline_timeout_seconds=35, now=t0)
    assert len(initial) == 2
    assert all(b.status == "offline" for b in initial)
    assert all(b.latest_fill_percent is None for b in initial)

    ingest_telemetry(
        db_session,
        TelemetryIn.model_validate(
            {
                "bin_id": "BIN_01",
                "packet_id": 1,
                "uptime_ms": 10000,
                "distance_cm": 12.0,
                "fill_percent": 75.0,
                "temperature_c": 25.5,
                "humidity": 61.0,
                "mq_type": "MQ",
                "gas_raw": 800,
            }
        ),
        now=t0,
    )

    updated = list_bins_summary(
        db_session,
        offline_timeout_seconds=35,
        now=t0 + timedelta(seconds=10),
    )
    bin_01 = next(b for b in updated if b.bin_id == "BIN_01")
    bin_02 = next(b for b in updated if b.bin_id == "BIN_02")

    assert bin_01.status == "online"
    assert bin_01.latest_fill_percent == 75.0
    assert bin_01.latest_gas_raw == 800
    assert bin_01.last_transport == "wifi"
    assert bin_02.status == "offline"
    assert bin_02.latest_fill_percent is None
