"""Tests for Stage 8-9 simulation engine, Dijkstra routing, fleet dispatch, and collection."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, load_risk_config, load_simulation_config
from app.database import create_db_engine, create_session_factory, init_db
from app.models import Alert, Bin, CollectionEvent, SimulatedBin, SimulatedTruck, Telemetry
from app.schemas import TelemetryIn
from app.services.calibration import save_bin_calibration
from app.services.fleet_service import dispatch_truck
from app.services.ingestion import ingest_telemetry
from app.services.routing import RoadGraph
from app.services.simulation_engine import SimulationEngine
from ml.export_dataset import export_real_dataset


def test_dijkstra_shortest_path_routing() -> None:
    sim_cfg = load_simulation_config()
    graph = RoadGraph(sim_cfg.road_network)
    waypoints, dist = graph.shortest_path("N_DEPOT", "N_F1")
    assert waypoints[0].node_id == "N_DEPOT"
    assert waypoints[-1].node_id == "N_F1"
    assert len(waypoints) >= 4
    assert dist > 0


def test_simulated_bins_and_trucks_initialized(client: TestClient) -> None:
    resp = client.get("/api/simulation/state")
    assert resp.status_code == 200
    body = resp.json()
    assert body["running"] is False
    assert len(body["simulated_bins"]) == 8
    assert [b["bin_id"] for b in body["simulated_bins"]] == [
        f"SIM_0{i}" for i in range(1, 9)
    ]
    assert [t["truck_id"] for t in body["trucks"]] == ["TRUCK_01", "TRUCK_02"]
    assert all(t["state"] == "IDLE" for t in body["trucks"])


def test_deterministic_simulation_steps(tmp_path) -> None:
    def _run_once(db_name: str) -> list[tuple[str, float, float]]:
        s = Settings(
            app_env="testing",
            database_url=f"sqlite:///{(tmp_path / db_name).as_posix()}",
            mqtt_enabled=False,
        )
        eng = create_db_engine(s.database_url)
        sf = create_session_factory(eng)
        init_db(eng, sf)
        sim = SimulationEngine(s, sf)
        sim.initialize()
        sim.update_settings(auto_dispatch=False)
        for _ in range(3):
            sim.step(dt_seconds=1.0)
        with sf() as session:
            rows = session.query(SimulatedBin).order_by(SimulatedBin.bin_id).all()
            out = [(r.bin_id, r.fill_percent, r.gas_relative_percent) for r in rows]
        eng.dispose()
        return out

    run_a = _run_once("det_a.db")
    run_b = _run_once("det_b.db")
    assert run_a == run_b


def test_start_pause_reset_preserves_physical_data(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        save_bin_calibration(
            session, "BIN_01", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "fill_percent": 82.0,
                    "temperature_c": 27.0,
                    "humidity": 60.0,
                    "mq_type": "MQ135",
                    "gas_raw": 650,
                }
            ),
        )

    assert client.post("/api/simulation/start").json()["running"] is True
    assert client.post("/api/simulation/pause").json()["running"] is False

    # Modify a simulated bin, then reset
    r_upd = client.patch(
        "/api/simulation/bins/SIM_01",
        json={"fill_percent": 99.0, "trigger_high_risk": True},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["risk_level"] == "HIGH"

    r_reset = client.post("/api/simulation/reset")
    assert r_reset.status_code == 200
    sim_01 = next(b for b in r_reset.json()["simulated_bins"] if b["bin_id"] == "SIM_01")
    assert sim_01["fill_percent"] == 38.0

    # Physical telemetry and alerts remain untouched
    with session_factory() as session:
        assert session.query(Telemetry).count() == 1
        assert session.query(Alert).filter(Alert.bin_id == "BIN_01").count() >= 1
        bundle = export_real_dataset(session)
        assert len(bundle.labels) == 1


def test_duplicate_mission_prevention_and_offline_exclusion(
    client: TestClient,
) -> None:
    # Offline BIN_01 is excluded from dispatch
    r_offline = client.post("/api/fleet/dispatch", json={"bin_id": "BIN_01"})
    assert r_offline.status_code == 409

    # Dispatch TRUCK_01 to SIM_06
    r1 = client.post(
        "/api/fleet/dispatch", json={"bin_id": "SIM_06", "truck_id": "TRUCK_01"}
    )
    assert r1.status_code == 200

    # Attempting to dispatch TRUCK_02 to the same bin SIM_06 must fail (409)
    r2 = client.post(
        "/api/fleet/dispatch", json={"bin_id": "SIM_06", "truck_id": "TRUCK_02"}
    )
    assert r2.status_code == 409

    # Queue ranks eligible bins descending and marks SIM_06 assigned
    q = client.get("/api/collection/queue").json()
    sim_06 = next(i for i in q if i["bin_id"] == "SIM_06")
    assert sim_06["eligible_for_dispatch"] is False
    assert sim_06["assigned_truck_id"] == "TRUCK_01"


def test_simulated_collection_capacity_depot_return_and_unload(
    test_settings: Settings,
    db_engine,
    session_factory: sessionmaker[Session],
) -> None:
    sim = SimulationEngine(test_settings, session_factory)
    sim.initialize()
    sim.update_settings(speed=5.0, auto_dispatch=False)
    sim_cfg = load_simulation_config()
    risk_cfg = load_risk_config()

    # Set SIM_06 and SIM_03 high fill so TRUCK_01 reaches >=85% of 200 capacity (170)
    with session_factory() as session:
        for bid in ("SIM_06", "SIM_03"):
            sb = session.query(SimulatedBin).filter(SimulatedBin.bin_id == bid).one()
            sb.fill_percent = 92.0
            sb.gas_relative_percent = 60.0
        session.commit()

        dispatch_truck(
            session,
            sim_cfg=sim_cfg,
            risk_cfg=risk_cfg,
            offline_timeout_seconds=35,
            bin_id="SIM_06",
            truck_id="TRUCK_01",
        )

    # Step until SIM_06 collection completes
    for _ in range(10):
        sim.step(dt_seconds=1.0)
        with session_factory() as session:
            t1_chk = session.query(SimulatedTruck).filter(SimulatedTruck.truck_id == "TRUCK_01").one()
            if t1_chk.collection_count == 1:
                break

    with session_factory() as session:
        sb6 = session.query(SimulatedBin).filter(SimulatedBin.bin_id == "SIM_06").one()
        t1 = session.query(SimulatedTruck).filter(SimulatedTruck.truck_id == "TRUCK_01").one()
        assert sb6.fill_percent < 10.0
        assert t1.collection_count == 1
        assert t1.current_load >= 90.0

        # Dispatch TRUCK_01 to SIM_03 -> load exceeds 170 -> triggers RETURNING to depot
        dispatch_truck(
            session,
            sim_cfg=sim_cfg,
            risk_cfg=risk_cfg,
            offline_timeout_seconds=35,
            bin_id="SIM_03",
            truck_id="TRUCK_01",
        )

    for _ in range(25):
        sim.step(dt_seconds=1.0)

    with session_factory() as session:
        t1 = session.query(SimulatedTruck).filter(SimulatedTruck.truck_id == "TRUCK_01").one()
        assert t1.collection_count == 2
        assert t1.state == "IDLE"
        assert t1.current_load == 0.0
        assert t1.current_node_id == sim_cfg.depot.node_id


def test_physical_collection_awaiting_manual_and_telemetry_detection(
    client: TestClient,
    test_settings: Settings,
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        save_bin_calibration(
            session, "BIN_01", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "fill_percent": 85.0,
                    "temperature_c": 27.0,
                    "humidity": 60.0,
                    "mq_type": "MQ135",
                    "gas_raw": 650,
                }
            ),
            now=now - timedelta(seconds=2),
        )

    r_disp = client.post(
        "/api/fleet/dispatch", json={"bin_id": "BIN_01", "truck_id": "TRUCK_01"}
    )
    assert r_disp.status_code == 200
    ev_id = r_disp.json()["id"]

    # Step simulation engine on app.state until truck arrives at BIN_01
    sim_engine: SimulationEngine = client.app.state.simulation_engine  # type: ignore[attr-defined]
    sim_engine.update_settings(speed=5.0, auto_dispatch=False)
    for _ in range(10):
        sim_engine.step(dt_seconds=1.0)

    events = client.get("/api/collection/events", params={"bin_id": "BIN_01"}).json()
    assert events[0]["status"] == "awaiting_manual_collection"

    # Physical bin telemetry & alerts must NOT have been reset
    bin1 = client.get("/api/bins/BIN_01").json()
    assert bin1["latest_telemetry"]["fill_percent"] == 85.0
    alerts = client.get("/api/bins/BIN_01/alerts", params={"status": "active"}).json()
    assert any(a["alert_type"] == "BIN_FILL_HIGH" for a in alerts)

    # Confirm manually
    r_conf = client.post(
        f"/api/collection/events/{ev_id}/confirm",
        json={"notes": "Emptied by crew A"},
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["status"] == "completed"
    assert r_conf.json()["completion_method"] == "manual_confirmed"
    assert r_conf.json()["fill_after"] == 85.0

    # Test telemetry-detected emptying on a second physical dispatch
    r_disp2 = client.post(
        "/api/fleet/dispatch", json={"bin_id": "BIN_01", "truck_id": "TRUCK_01"}
    )
    assert r_disp2.status_code == 200
    ev2_id = r_disp2.json()["id"]
    for _ in range(10):
        sim_engine.step(dt_seconds=1.0)

    # Real sensor reports emptied bin: must require 3 distinct consecutive valid real readings
    t_after = datetime.now(timezone.utc) + timedelta(seconds=1)
    with session_factory() as session:
        # 1st real reading + synthetic reading + unknown provenance reading -> NOT enough
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 2,
                    "uptime_ms": 20000,
                    "fill_percent": 8.0,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 520,
                }
            ),
            now=t_after,
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 3,
                    "uptime_ms": 30000,
                    "fill_percent": 5.0,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 510,
                    "is_synthetic": True,
                }
            ),
            now=t_after + timedelta(seconds=1),
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 4,
                    "uptime_ms": 40000,
                    "fill_percent": 5.0,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 510,
                    "data_provenance": "unknown",
                }
            ),
            now=t_after + timedelta(seconds=2),
        )
    sim_engine.step(dt_seconds=1.0)
    ev2 = next(
        e for e in client.get("/api/collection/events").json() if e["id"] == ev2_id
    )
    assert ev2["status"] == "awaiting_manual_collection"

    # 2nd and 3rd distinct valid real readings -> completes!
    with session_factory() as session:
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 5,
                    "uptime_ms": 50000,
                    "fill_percent": 7.5,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 515,
                }
            ),
            now=t_after + timedelta(seconds=3),
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 6,
                    "uptime_ms": 60000,
                    "fill_percent": 7.0,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 512,
                }
            ),
            now=t_after + timedelta(seconds=4),
        )
    sim_engine.step(dt_seconds=1.0)
    ev2 = next(
        e for e in client.get("/api/collection/events").json() if e["id"] == ev2_id
    )
    assert ev2["status"] == "completed"
    assert ev2["completion_method"] == "telemetry_detected"
    assert ev2["fill_after"] == 7.0


def test_simulation_api_validation_and_lifecycle_cleanup(client: TestClient) -> None:
    assert client.patch("/api/simulation/settings", json={"speed": 99.0}).status_code == 422
    assert (
        client.patch("/api/simulation/bins/SIM_99", json={"fill_percent": 50.0}).status_code
        == 404
    )
    assert (
        client.post("/api/collection/events/99999/confirm", json={}).status_code == 404
    )
    sim_engine: SimulationEngine = client.app.state.simulation_engine  # type: ignore[attr-defined]
    sim_engine.stop_background_loop()
    assert sim_engine.running is False


def test_insufficient_capacity_and_waste_conservation(
    test_settings: Settings,
    db_engine,
    session_factory: sessionmaker[Session],
) -> None:
    sim = SimulationEngine(test_settings, session_factory)
    sim.initialize()
    sim.update_settings(speed=5.0, auto_dispatch=False)
    sim_cfg = load_simulation_config()
    risk_cfg = load_risk_config()

    # Load TRUCK_01 to 150/200 (remaining = 50), and set SIM_01 fill=80
    with session_factory() as session:
        t1 = session.query(SimulatedTruck).filter(SimulatedTruck.truck_id == "TRUCK_01").one()
        t1.current_load = 150.0
        sb1 = session.query(SimulatedBin).filter(SimulatedBin.bin_id == "SIM_01").one()
        sb1.fill_percent = 80.0
        session.commit()

        # Dispatching TRUCK_01 (remaining 50) to SIM_01 (fill 80) must return None
        ev = dispatch_truck(
            session,
            sim_cfg=sim_cfg,
            risk_cfg=risk_cfg,
            offline_timeout_seconds=35,
            bin_id="SIM_01",
            truck_id="TRUCK_01",
        )
        assert ev is None

        # Now dispatch TRUCK_01 when SIM_01 fill=40 (fits in remaining 50),
        # then simulate bin fill rising to 75 while TRUCK_01 is en route.
        sb1.fill_percent = 40.0
        session.commit()
        ev2 = dispatch_truck(
            session,
            sim_cfg=sim_cfg,
            risk_cfg=risk_cfg,
            offline_timeout_seconds=35,
            bin_id="SIM_01",
            truck_id="TRUCK_01",
        )
        assert ev2 is not None
        sb1.fill_percent = 75.0
        session.commit()

    # Step until TRUCK_01 completes collection (freeze bin growth by pausing bin status)
    with session_factory() as session:
        sb1 = session.query(SimulatedBin).filter(SimulatedBin.bin_id == "SIM_01").one()
        sb1.simulation_status = "paused"
        session.commit()

    for _ in range(10):
        sim.step(dt_seconds=1.0)
        with session_factory() as session:
            t1 = session.query(SimulatedTruck).filter(SimulatedTruck.truck_id == "TRUCK_01").one()
            if t1.collection_count == 1:
                break

    with session_factory() as session:
        sb1 = session.query(SimulatedBin).filter(SimulatedBin.bin_id == "SIM_01").one()
        t1 = session.query(SimulatedTruck).filter(SimulatedTruck.truck_id == "TRUCK_01").one()
        # Exact waste conservation: remaining capacity was 50, bin had 75 -> 50 collected, 25 remains!
        assert t1.current_load == 200.0
        assert sb1.fill_percent == 25.0


def test_concurrent_dispatch_and_lock_coordination(
    test_settings: Settings,
    db_engine,
    session_factory: sessionmaker[Session],
) -> None:
    sim = SimulationEngine(test_settings, session_factory)
    sim.initialize()

    def _try_dispatch():
        return sim.manual_dispatch(bin_id="SIM_06")

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_try_dispatch) for _ in range(4)]

    successes = 0
    conflicts = 0
    for f in futures:
        try:
            if f.result() is not None:
                successes += 1
        except ValueError:
            conflicts += 1

    assert successes == 1
    assert conflicts == 3


def test_reset_during_active_physical_collection_and_confirmation_guards(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        save_bin_calibration(
            session, "BIN_01", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "fill_percent": 85.0,
                    "temperature_c": 27.0,
                    "humidity": 60.0,
                    "mq_type": "MQ135",
                    "gas_raw": 650,
                }
            ),
            now=now,
        )

    r_disp = client.post(
        "/api/fleet/dispatch", json={"bin_id": "BIN_01", "truck_id": "TRUCK_01"}
    )
    assert r_disp.status_code == 200
    ev_id = r_disp.json()["id"]

    # Premature confirmation while EN_ROUTE must be rejected (409)
    assert client.post(f"/api/collection/events/{ev_id}/confirm", json={}).status_code == 409

    # Reset simulation during active physical collection -> event cancelled, physical data preserved
    r_reset = client.post("/api/simulation/reset")
    assert r_reset.status_code == 200

    ev_after = next(
        e for e in client.get("/api/collection/events").json() if e["id"] == ev_id
    )
    assert ev_after["status"] == "cancelled"

    # Confirming cancelled event must be rejected (409)
    assert client.post(f"/api/collection/events/{ev_id}/confirm", json={}).status_code == 409

    # Future dispatch to BIN_01 is NOT blocked
    r_disp2 = client.post(
        "/api/fleet/dispatch", json={"bin_id": "BIN_01", "truck_id": "TRUCK_01"}
    )
    assert r_disp2.status_code == 200
    ev2_id = r_disp2.json()["id"]

    sim_engine: SimulationEngine = client.app.state.simulation_engine  # type: ignore[attr-defined]
    sim_engine.update_settings(speed=5.0, auto_dispatch=False)
    for _ in range(10):
        sim_engine.step(dt_seconds=1.0)

    # First confirmation succeeds; repeated confirmation is idempotent
    r_c1 = client.post(f"/api/collection/events/{ev2_id}/confirm", json={})
    assert r_c1.status_code == 200
    comp_at = r_c1.json()["completion_at"]

    r_c2 = client.post(f"/api/collection/events/{ev2_id}/confirm", json={})
    assert r_c2.status_code == 200
    assert r_c2.json()["completion_at"] == comp_at


def test_complete_software_only_simulation_lifecycle(
    test_settings: Settings,
    db_engine,
    session_factory: sessionmaker[Session],
) -> None:
    """End-to-end: high priority -> auto-dispatch -> travel -> arrive -> collect -> return/depot."""
    sim = SimulationEngine(test_settings, session_factory)
    sim.initialize()
    sim.update_settings(speed=4.0, auto_dispatch=True)
    sim.update_simulated_bin("SIM_01", trigger_high_risk=True)

    # Run ticks until SIM_01 is collected and a truck completes >= 1 mission
    collected = False
    for _ in range(30):
        sim.step(dt_seconds=1.0)
        with session_factory() as session:
            ev = (
                session.query(CollectionEvent)
                .filter(CollectionEvent.bin_id == "SIM_01", CollectionEvent.status == "completed")
                .first()
            )
            if ev is not None:
                collected = True
                assert ev.completion_method == "simulated_auto"
                assert ev.fill_before is not None and ev.fill_after is not None
                assert ev.fill_after < ev.fill_before
                break

    assert collected is True
