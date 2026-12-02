"""Tests for threshold config, risk engine, priority engine, alerts, and intelligence APIs."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.config import PriorityWeightsConfig, load_risk_config
from app.models import Alert
from app.schemas import TelemetryIn
from app.services.calibration import save_bin_calibration
from app.services.ingestion import ingest_telemetry
from app.services.risk_engine import classify_risk_from_values


def test_risk_config_weights_must_sum_to_one() -> None:
    with pytest.raises(ValueError):
        PriorityWeightsConfig(fill=0.5, gas=0.5, temperature=0.1, humidity=0.1)


@pytest.mark.parametrize(
    "gas_rel,temp,hum,expected",
    [
        (None, 25.0, 50.0, "UNKNOWN"),
        (10.0, None, 50.0, "UNKNOWN"),
        (10.0, 25.0, None, "UNKNOWN"),
        (19.99, 29.99, 59.99, "LOW"),
        (10.0, 35.0, 59.99, "LOW"),
        (10.0, 35.0, 80.0, "MEDIUM"),
        (20.0, 25.0, 50.0, "MEDIUM"),
        (49.99, 29.99, 70.0, "MEDIUM"),
        (20.0, 30.0, 60.0, "HIGH"),
        (50.0, 20.0, 40.0, "HIGH"),
    ],
)
def test_risk_classification_boundaries(gas_rel, temp, hum, expected) -> None:
    cfg = load_risk_config()
    level, _, _, _, _ = classify_risk_from_values(gas_rel, temp, hum, cfg)
    assert level == expected


def test_priority_scoring_missing_values_and_offline_ranking(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        save_bin_calibration(
            session, "BIN_01", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        save_bin_calibration(
            session, "BIN_02", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        # BIN_01: online, complete readings (fill=80, gas_rel=50 -> gas_score=100, temp=30 -> 50, hum=60 -> 60)
        # score = 0.45*80 + 0.35*100 + 0.10*50 + 0.10*60 = 36 + 35 + 5 + 6 = 82.0 (HIGH)
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "distance_cm": 10.0,
                    "fill_percent": 80.0,
                    "temperature_c": 30.0,
                    "humidity": 60.0,
                    "mq_type": "MQ135",
                    "gas_raw": 750,
                }
            ),
            now=now - timedelta(seconds=5),
        )
        # BIN_02: offline (older than 35s) with missing fill_percent
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_02",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "distance_cm": None,
                    "fill_percent": None,
                    "temperature_c": 25.0,
                    "humidity": 50.0,
                    "mq_type": "MQ135",
                    "gas_raw": 550,
                }
            ),
            now=now - timedelta(seconds=120),
        )

    r_prio1 = client.get("/api/bins/BIN_01/priority")
    assert r_prio1.status_code == 200
    p1 = r_prio1.json()
    assert p1["priority_level"] == "HIGH"
    assert p1["priority_score"] == 82.0
    assert p1["is_complete"] is True

    r_prio2 = client.get("/api/bins/BIN_02/priority")
    assert r_prio2.status_code == 200
    p2 = r_prio2.json()
    assert p2["priority_level"] == "UNAVAILABLE"
    assert p2["priority_score"] is None
    assert p2["is_offline"] is True
    assert "fill_percent" in p2["missing_fields"]

    r_ranked = client.get("/api/collection/priorities")
    assert r_ranked.status_code == 200
    ranked_body = r_ranked.json()
    assert [b["bin_id"] for b in ranked_body["ranked_bins"]] == ["BIN_01"]
    assert [b["bin_id"] for b in ranked_body["offline_bins"]] == ["BIN_02"]


def test_alert_creation_deduplication_and_auto_resolution(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    t0 = datetime.now(timezone.utc) - timedelta(seconds=10)
    with session_factory() as session:
        save_bin_calibration(
            session, "BIN_01", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        # Packet 1: triggers BIN_FILL_HIGH, GAS_ELEVATED, DECOMPOSITION_RISK_HIGH
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "distance_cm": 5.0,
                    "fill_percent": 90.0,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 800,  # +60%
                }
            ),
            now=t0,
        )
        # Packet 2: continuing condition -> must NOT create duplicate active alerts
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 2,
                    "uptime_ms": 20000,
                    "distance_cm": 5.0,
                    "fill_percent": 91.0,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 810,
                }
            ),
            now=t0 + timedelta(seconds=5),
        )
        active_bin1 = (
            session.query(Alert)
            .filter(Alert.bin_id == "BIN_01", Alert.status == "active")
            .all()
        )
        active_types = sorted(a.alert_type for a in active_bin1)
        assert active_types == [
            "BIN_FILL_HIGH",
            "DECOMPOSITION_RISK_HIGH",
            "GAS_ELEVATED",
        ]

        # Packet 3: conditions clear well below hysteresis -> alerts auto-resolve
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 3,
                    "uptime_ms": 30000,
                    "distance_cm": 35.0,
                    "fill_percent": 20.0,
                    "temperature_c": 25.0,
                    "humidity": 50.0,
                    "mq_type": "MQ135",
                    "gas_raw": 510,  # +2%
                }
            ),
            now=t0 + timedelta(seconds=8),
        )

    r_alerts = client.get("/api/bins/BIN_01/alerts", params={"status": "active"})
    assert r_alerts.status_code == 200
    assert r_alerts.json() == []

    r_resolved = client.get("/api/bins/BIN_01/alerts", params={"status": "resolved"})
    assert r_resolved.status_code == 200
    assert len(r_resolved.json()) >= 3

    r_risk = client.get("/api/bins/BIN_01/risk")
    assert r_risk.status_code == 200
    assert r_risk.json()["risk_level"] == "LOW"

    r_stats = client.get("/api/stats/risk")
    assert r_stats.status_code == 200
    stats_body = r_stats.json()
    assert stats_body["online_bins"] == 1
    assert stats_body["offline_bins"] == 1
    assert stats_body["low_risk_bins"] == 1
    assert stats_body["unknown_risk_bins"] == 0
