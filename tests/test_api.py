"""API integration tests using FastAPI TestClient and isolated SQLite."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.database import create_db_engine, create_session_factory, init_db
from app.main import create_app
from app.schemas import TelemetryIn
from app.services.ingestion import ingest_telemetry


def _seed_sample_telemetry(session_factory: sessionmaker[Session]) -> None:
    base_time = datetime.now(timezone.utc) - timedelta(seconds=20)
    with session_factory() as session:
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "distance_cm": 14.0,
                    "fill_percent": 72.0,
                    "temperature_c": 26.5,
                    "humidity": 60.0,
                    "mq_type": "MQ",
                    "gas_raw": 710,
                }
            ),
            now=base_time,
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 2,
                    "uptime_ms": 20000,
                    "distance_cm": 13.0,
                    "fill_percent": 74.0,
                    "temperature_c": 26.7,
                    "humidity": 60.2,
                    "mq_type": "MQ",
                    "gas_raw": 730,
                }
            ),
            now=base_time + timedelta(seconds=10),
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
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
                    "received_at": (base_time + timedelta(seconds=15)).isoformat(),
                }
            ),
            now=base_time + timedelta(seconds=15),
        )


def test_health_endpoint_ok_when_mqtt_disabled(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database_connected"] is True
    assert body["mqtt_enabled"] is False
    assert body["mqtt_connected"] is False


def test_health_endpoint_degraded_when_mqtt_enabled_and_disconnected(tmp_path) -> None:
    db_file = tmp_path / "degraded_health.db"
    settings = Settings(
        app_env="testing",
        database_url=f"sqlite:///{db_file.as_posix()}",
        mqtt_enabled=True,
        mqtt_host="127.0.0.1",
        mqtt_port=18899,  # unreachable port
    )
    eng = create_db_engine(settings.database_url)
    sf = create_session_factory(eng)
    init_db(eng, sf)
    app = create_app(settings_override=settings, engine_override=eng, session_factory_override=sf)
    try:
        with TestClient(app) as tc:
            resp = tc.get("/api/health")
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "degraded"
            assert body["database_connected"] is True
            assert body["mqtt_enabled"] is True
            assert body["mqtt_connected"] is False
    finally:
        eng.dispose()


def test_bins_endpoints_before_and_after_telemetry(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    # Before telemetry
    r_bins = client.get("/api/bins")
    assert r_bins.status_code == 200
    assert len(r_bins.json()) == 2
    assert all(b["status"] == "offline" for b in r_bins.json())

    r_latest_empty = client.get("/api/bins/BIN_01/latest")
    assert r_latest_empty.status_code == 200
    assert r_latest_empty.json() == {
        "bin_id": "BIN_01",
        "has_telemetry": False,
        "telemetry": None,
    }

    # Unknown bin
    assert client.get("/api/bins/BIN_999").status_code == 404
    assert client.get("/api/bins/BIN_999/latest").status_code == 404
    assert client.get("/api/bins/BIN_999/history").status_code == 404

    # Seed telemetry
    _seed_sample_telemetry(session_factory)

    r_bin1 = client.get("/api/bins/BIN_01")
    assert r_bin1.status_code == 200
    assert r_bin1.json()["status"] == "online"
    assert r_bin1.json()["latest_telemetry"]["packet_id"] == 2

    r_latest1 = client.get("/api/bins/BIN_01/latest")
    assert r_latest1.status_code == 200
    assert r_latest1.json()["has_telemetry"] is True
    assert r_latest1.json()["telemetry"]["gas_raw"] == 730


def test_telemetry_filtering_and_pagination(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    _seed_sample_telemetry(session_factory)

    # Filter by transport
    r_lora = client.get("/api/telemetry", params={"transport": "lora"})
    assert r_lora.status_code == 200
    assert r_lora.json()["total"] == 1
    assert r_lora.json()["items"][0]["bin_id"] == "BIN_02"

    # Pagination on bin history
    r_hist = client.get("/api/bins/BIN_01/history", params={"limit": 1, "offset": 1})
    assert r_hist.status_code == 200
    hist_body = r_hist.json()
    assert hist_body["total"] == 2
    assert len(hist_body["items"]) == 1
    assert hist_body["items"][0]["packet_id"] == 1

    # Invalid pagination / date range
    assert client.get("/api/telemetry", params={"limit": 5000}).status_code == 422
    assert (
        client.get(
            "/api/telemetry",
            params={
                "start": "2026-12-03T00:00:00Z",
                "end": "2026-12-01T00:00:00Z",
            },
        ).status_code
        == 422
    )


def test_stats_endpoints(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    _seed_sample_telemetry(session_factory)

    r_comm = client.get("/api/stats/communication")
    assert r_comm.status_code == 200
    comm = r_comm.json()
    assert comm["total_received_packets"] == 3
    assert comm["wifi_packets"] == 2
    assert comm["lora_packets"] == 1
    assert comm["average_lora_rssi_dbm"] == -45.0
    assert comm["average_lora_snr_db"] == 9.5

    r_over = client.get("/api/stats/overview")
    assert r_over.status_code == 200
    over = r_over.json()
    assert over["total_physical_bins"] == 2
    assert over["online_bins"] == 2
    assert over["offline_bins"] == 0
    assert over["bins_above_fill_threshold"] == 1
    assert over["total_telemetry_records"] == 3
