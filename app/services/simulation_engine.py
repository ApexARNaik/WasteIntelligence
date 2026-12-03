"""Single thread-safe simulation engine for simulated bins, alerts, and trucks."""

from datetime import datetime, timezone
import json
import logging
import math
import random
import threading

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import (
    RiskConfig,
    Settings,
    SimulationConfig,
    load_risk_config,
    load_simulation_config,
)
from app.models import (
    CollectionEvent,
    SimulatedAlert,
    SimulatedBin,
    SimulatedTruck,
)
from app.services.collection_service import (
    check_physical_telemetry_emptied,
    confirm_physical_collection,
)
from app.services.fleet_service import build_unified_queue, dispatch_truck
from app.services.priority_engine import clamp
from app.services.risk_engine import classify_risk_from_values
from app.services.routing import RoadGraph

logger = logging.getLogger(__name__)


def _compute_simulated_metrics(
    fill_percent: float,
    gas_rel: float,
    temp_c: float,
    humidity: float,
    risk_cfg: RiskConfig,
) -> tuple[str, float, str]:
    """Reuse backend threshold & weighted priority methodology for simulated bins."""
    risk_level, _, _, _, _ = classify_risk_from_values(
        gas_relative_percent=gas_rel,
        temperature_c=temp_c,
        humidity=humidity,
        risk_config=risk_cfg,
    )
    w = risk_cfg.priority_weights
    fill_score = clamp(fill_percent, 0.0, 100.0)
    gas_score = clamp(gas_rel * 2.0, 0.0, 100.0)
    temp_score = clamp((temp_c - 20.0) * 5.0, 0.0, 100.0)
    hum_score = clamp(humidity, 0.0, 100.0)

    score = round(
        w.fill * fill_score
        + w.gas * gas_score
        + w.temperature * temp_score
        + w.humidity * hum_score,
        2,
    )
    if score >= risk_cfg.priority_thresholds.high:
        prio_level = "HIGH"
    elif score >= risk_cfg.priority_thresholds.medium:
        prio_level = "MEDIUM"
    else:
        prio_level = "LOW"

    return risk_level, score, prio_level


def _upsert_sim_alert(
    session: Session,
    *,
    bin_id: str,
    alert_type: str,
    severity: str,
    message: str,
    observed_value: float | None,
    threshold_value: float | None,
    now: datetime,
) -> None:
    existing = session.scalar(
        select(SimulatedAlert)
        .where(
            SimulatedAlert.bin_id == bin_id,
            SimulatedAlert.alert_type == alert_type,
            SimulatedAlert.status == "active",
        )
        .limit(1)
    )
    if existing is not None:
        existing.severity = severity
        existing.message = message
        existing.observed_value = observed_value
        existing.threshold_value = threshold_value
        existing.updated_at = now
        return

    session.add(
        SimulatedAlert(
            bin_id=bin_id,
            alert_type=alert_type,
            severity=severity,
            message=message,
            observed_value=observed_value,
            threshold_value=threshold_value,
            status="active",
            created_at=now,
            updated_at=now,
            resolved_at=None,
        )
    )


def _resolve_sim_alert(
    session: Session,
    *,
    bin_id: str,
    alert_type: str,
    now: datetime,
) -> None:
    active = session.scalars(
        select(SimulatedAlert).where(
            SimulatedAlert.bin_id == bin_id,
            SimulatedAlert.alert_type == alert_type,
            SimulatedAlert.status == "active",
        )
    ).all()
    for a in active:
        a.status = "resolved"
        a.resolved_at = now
        a.updated_at = now


def sync_simulated_alerts(
    session: Session,
    sb: SimulatedBin,
    risk_cfg: RiskConfig,
    now: datetime,
) -> None:
    """Evaluate threshold alerts exclusively in the simulated_alerts table."""
    margin = risk_cfg.alerts.hysteresis_margin
    t = risk_cfg.thresholds

    if sb.fill_percent >= t.fill_percent.high:
        _upsert_sim_alert(
            session,
            bin_id=sb.bin_id,
            alert_type="SIM_BIN_FILL_HIGH",
            severity="HIGH",
            message=f"[SIMULATED] Fill level is {sb.fill_percent:.1f}% (>= {t.fill_percent.high}%)",
            observed_value=sb.fill_percent,
            threshold_value=t.fill_percent.high,
            now=now,
        )
    elif sb.fill_percent < (t.fill_percent.high - margin):
        _resolve_sim_alert(session, bin_id=sb.bin_id, alert_type="SIM_BIN_FILL_HIGH", now=now)

    if sb.gas_relative_percent >= t.gas_relative_percent.high:
        _upsert_sim_alert(
            session,
            bin_id=sb.bin_id,
            alert_type="SIM_GAS_ELEVATED",
            severity="HIGH",
            message=f"[SIMULATED] Gas response is {sb.gas_relative_percent:.1f}% (>= {t.gas_relative_percent.high}%)",
            observed_value=sb.gas_relative_percent,
            threshold_value=t.gas_relative_percent.high,
            now=now,
        )
    elif sb.gas_relative_percent >= t.gas_relative_percent.medium:
        _upsert_sim_alert(
            session,
            bin_id=sb.bin_id,
            alert_type="SIM_GAS_ELEVATED",
            severity="MEDIUM",
            message=f"[SIMULATED] Gas response is {sb.gas_relative_percent:.1f}% (>= {t.gas_relative_percent.medium}%)",
            observed_value=sb.gas_relative_percent,
            threshold_value=t.gas_relative_percent.medium,
            now=now,
        )
    elif sb.gas_relative_percent < (t.gas_relative_percent.medium - margin):
        _resolve_sim_alert(session, bin_id=sb.bin_id, alert_type="SIM_GAS_ELEVATED", now=now)

    if sb.risk_level == "HIGH":
        _upsert_sim_alert(
            session,
            bin_id=sb.bin_id,
            alert_type="SIM_DECOMPOSITION_RISK_HIGH",
            severity="HIGH",
            message="[SIMULATED] Indicative decomposition risk is HIGH",
            observed_value=sb.gas_relative_percent,
            threshold_value=None,
            now=now,
        )
    elif sb.risk_level in ("LOW", "MEDIUM"):
        _resolve_sim_alert(
            session, bin_id=sb.bin_id, alert_type="SIM_DECOMPOSITION_RISK_HIGH", now=now
        )


class SimulationEngine:
    """Thread-safe controller for simulated bins, trucks, and collection ticks."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._sim_cfg: SimulationConfig = load_simulation_config(
            settings.simulation_config_path
        )
        self._running: bool = False
        self._speed: float = self._sim_cfg.default_speed
        self._auto_dispatch: bool = self._sim_cfg.auto_dispatch
        self._tick_count: int = 0
        self._rng = random.Random(self._sim_cfg.seed)

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def speed(self) -> float:
        with self._lock:
            return self._speed

    @property
    def auto_dispatch(self) -> bool:
        with self._lock:
            return self._auto_dispatch

    @property
    def tick_count(self) -> int:
        with self._lock:
            return self._tick_count

    @property
    def sim_config(self) -> SimulationConfig:
        return self._sim_cfg

    def initialize(self) -> None:
        """Seed simulated bins and trucks if empty, without touching real data."""
        with self._lock, self._session_factory() as session:
            existing_bins = session.scalars(select(SimulatedBin.bin_id)).all()
            existing_trucks = session.scalars(select(SimulatedTruck.truck_id)).all()
            if not existing_bins or not existing_trucks:
                self._seed_entities(session)

    def _seed_entities(self, session: Session) -> None:
        now = datetime.now(timezone.utc)
        risk_cfg = load_risk_config(self._settings.risk_config_path)

        existing_bins = set(session.scalars(select(SimulatedBin.bin_id)).all())
        for cfg in self._sim_cfg.simulated_bins:
            if cfg.bin_id in existing_bins:
                continue
            risk_lvl, prio_score, prio_lvl = _compute_simulated_metrics(
                cfg.initial_fill,
                cfg.initial_gas_rel,
                cfg.initial_temp_c,
                cfg.initial_humidity,
                risk_cfg,
            )
            sb = SimulatedBin(
                bin_id=cfg.bin_id,
                name=cfg.name,
                sector=cfg.sector,
                node_id=cfg.node_id,
                x=cfg.x,
                y=cfg.y,
                fill_percent=cfg.initial_fill,
                gas_relative_percent=cfg.initial_gas_rel,
                temperature_c=cfg.initial_temp_c,
                humidity=cfg.initial_humidity,
                risk_level=risk_lvl,
                priority_score=prio_score,
                priority_level=prio_lvl,
                simulation_status="active",
                last_collection_at=None,
                updated_at=now,
            )
            session.add(sb)
            sync_simulated_alerts(session, sb, risk_cfg, now)

        existing_trucks = set(session.scalars(select(SimulatedTruck.truck_id)).all())
        for tcfg in self._sim_cfg.trucks:
            if tcfg.truck_id in existing_trucks:
                continue
            session.add(
                SimulatedTruck(
                    truck_id=tcfg.truck_id,
                    name=tcfg.name,
                    x=self._sim_cfg.depot.x,
                    y=self._sim_cfg.depot.y,
                    current_node_id=self._sim_cfg.depot.node_id,
                    capacity=self._sim_cfg.truck_capacity,
                    current_load=0.0,
                    state="IDLE",
                    assigned_bin_id=None,
                    assigned_event_id=None,
                    route_json="[]",
                    route_index=0,
                    segment_progress=0.0,
                    collection_count=0,
                    updated_at=now,
                )
            )
        session.commit()

    def start_background_loop(self) -> None:
        """Start the single background tick loop daemon thread."""
        with self._lock:
            self.initialize()
            if self._settings.simulation_autostart:
                self._running = True
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="waste-simulation-loop",
                daemon=True,
            )
            self._thread.start()

    def stop_background_loop(self) -> None:
        """Cleanly stop the background simulation loop on shutdown."""
        with self._lock:
            self._running = False
            self._stop_event.set()
            thread = self._thread
            self._thread = None
        if thread is not None:
            thread.join(timeout=3.0)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            interval = self._sim_cfg.tick_interval_seconds
            if self.running:
                try:
                    self.step(dt_seconds=interval)
                except Exception as exc:
                    logger.exception("Error in simulation tick: %s", exc)
            self._stop_event.wait(interval)

    def start(self) -> None:
        with self._lock:
            self._running = True

    def pause(self) -> None:
        with self._lock:
            self._running = False

    def update_settings(
        self, *, speed: float | None = None, auto_dispatch: bool | None = None
    ) -> None:
        with self._lock:
            if speed is not None:
                self._speed = speed
            if auto_dispatch is not None:
                self._auto_dispatch = auto_dispatch

    def reset(self) -> None:
        """Reset ONLY simulated entities back to initial seeded state.

        Safely cancels unfinished physical collection events so they do not
        block future dispatch, while preserving all physical telemetry,
        calibrations, alerts, and completed collection history.
        """
        now = datetime.now(timezone.utc)
        with self._lock, self._session_factory() as session:
            self._running = False
            self._tick_count = 0
            self._rng = random.Random(self._sim_cfg.seed)

            unfinished_physical = session.scalars(
                select(CollectionEvent).where(
                    CollectionEvent.bin_type == "physical",
                    CollectionEvent.status.in_(
                        ("dispatched", "en_route", "collecting", "awaiting_manual_collection")
                    ),
                )
            ).all()
            for ev in unfinished_physical:
                ev.status = "cancelled"
                ev.completion_at = now
                ev.notes = "Cancelled due to simulation reset."

            session.execute(delete(SimulatedAlert))
            session.execute(delete(SimulatedTruck))
            session.execute(delete(SimulatedBin))
            session.execute(
                delete(CollectionEvent).where(CollectionEvent.bin_type == "simulated")
            )
            session.commit()
            self._seed_entities(session)

    def manual_dispatch(
        self, *, bin_id: str | None = None, truck_id: str | None = None
    ) -> CollectionEvent | None:
        """Thread-safe manual truck dispatch coordinated with simulation ticks."""
        with self._lock, self._session_factory() as session:
            risk_cfg = load_risk_config(self._settings.risk_config_path)
            return dispatch_truck(
                session,
                sim_cfg=self._sim_cfg,
                risk_cfg=risk_cfg,
                offline_timeout_seconds=self._settings.bin_offline_timeout_seconds,
                bin_id=bin_id,
                truck_id=truck_id,
                min_priority_score=0.0,
            )

    def confirm_physical_event(
        self, event_id: int, *, notes: str | None = None
    ) -> CollectionEvent:
        """Thread-safe manual physical collection confirmation."""
        with self._lock, self._session_factory() as session:
            return confirm_physical_collection(
                session,
                event_id=event_id,
                offline_timeout_seconds=self._settings.bin_offline_timeout_seconds,
                sim_cfg=self._sim_cfg,
                notes=notes,
            )

    def update_simulated_bin(
        self,
        bin_id: str,
        *,
        fill_percent: float | None = None,
        gas_relative_percent: float | None = None,
        temperature_c: float | None = None,
        humidity: float | None = None,
        trigger_high_risk: bool = False,
    ) -> SimulatedBin:
        """Thread-safe manual update of a simulated bin."""
        with self._lock, self._session_factory() as session:
            sb = session.scalar(select(SimulatedBin).where(SimulatedBin.bin_id == bin_id))
            if sb is None:
                raise LookupError(f"Simulated bin '{bin_id}' not found")

            risk_cfg = load_risk_config(self._settings.risk_config_path)
            now = datetime.now(timezone.utc)

            if trigger_high_risk:
                sb.fill_percent = 88.0 if fill_percent is None else fill_percent
                sb.gas_relative_percent = (
                    65.0 if gas_relative_percent is None else gas_relative_percent
                )
                sb.temperature_c = 36.0 if temperature_c is None else temperature_c
                sb.humidity = 82.0 if humidity is None else humidity
            else:
                if fill_percent is not None:
                    sb.fill_percent = fill_percent
                if gas_relative_percent is not None:
                    sb.gas_relative_percent = gas_relative_percent
                if temperature_c is not None:
                    sb.temperature_c = temperature_c
                if humidity is not None:
                    sb.humidity = humidity

            risk_lvl, prio_score, prio_lvl = _compute_simulated_metrics(
                sb.fill_percent,
                sb.gas_relative_percent,
                sb.temperature_c,
                sb.humidity,
                risk_cfg,
            )
            sb.risk_level = risk_lvl
            sb.priority_score = prio_score
            sb.priority_level = prio_lvl
            sb.updated_at = now
            sync_simulated_alerts(session, sb, risk_cfg, now)
            session.commit()
            session.refresh(sb)
            return sb

    def step(self, dt_seconds: float | None = None) -> None:
        """Advance simulated bins, trucks, and auto-dispatch by one deterministic tick."""
        dt = dt_seconds if dt_seconds is not None else self._sim_cfg.tick_interval_seconds
        now = datetime.now(timezone.utc)
        with self._lock, self._session_factory() as session:
            risk_cfg = load_risk_config(self._settings.risk_config_path)
            self._tick_count += 1

            # 1. Advance simulated bin values gradually
            sim_bins = session.scalars(
                select(SimulatedBin).order_by(SimulatedBin.bin_id.asc())
            ).all()
            for sb in sim_bins:
                if sb.simulation_status != "active":
                    continue
                fill_inc = self._rng.uniform(*self._sim_cfg.fill_increment_range) * self._speed
                gas_delta = self._rng.uniform(*self._sim_cfg.gas_delta_range) * self._speed
                temp_delta = self._rng.uniform(-0.3, 0.3) * self._speed
                hum_delta = self._rng.uniform(-0.8, 0.8) * self._speed

                sb.fill_percent = round(clamp(sb.fill_percent + fill_inc, 0.0, 100.0), 2)
                sb.gas_relative_percent = round(
                    clamp(sb.gas_relative_percent + gas_delta, 0.0, 120.0), 2
                )
                sb.temperature_c = round(
                    clamp(sb.temperature_c + temp_delta, *self._sim_cfg.temp_range_c), 2
                )
                sb.humidity = round(
                    clamp(sb.humidity + hum_delta, *self._sim_cfg.humidity_range), 2
                )
                risk_lvl, prio_score, prio_lvl = _compute_simulated_metrics(
                    sb.fill_percent,
                    sb.gas_relative_percent,
                    sb.temperature_c,
                    sb.humidity,
                    risk_cfg,
                )
                sb.risk_level = risk_lvl
                sb.priority_score = prio_score
                sb.priority_level = prio_lvl
                sb.updated_at = now
                sync_simulated_alerts(session, sb, risk_cfg, now)

            session.commit()

            # 2. Check physical events awaiting manual collection for telemetry drop
            check_physical_telemetry_emptied(
                session,
                offline_timeout_seconds=self._settings.bin_offline_timeout_seconds,
                sim_cfg=self._sim_cfg,
                now=now,
            )

            # 3. Advance truck positions and state transitions
            self._advance_trucks(session, risk_cfg, dt, now)

            # 4. Auto-dispatch idle trucks to eligible bins (>= medium priority)
            if self._auto_dispatch:
                while True:
                    ev = dispatch_truck(
                        session,
                        sim_cfg=self._sim_cfg,
                        risk_cfg=risk_cfg,
                        offline_timeout_seconds=self._settings.bin_offline_timeout_seconds,
                        min_priority_score=risk_cfg.priority_thresholds.medium,
                        now=now,
                    )
                    if ev is None:
                        break

                # If any loaded IDLE truck lacks remaining capacity for remaining eligible bins,
                # return it to the depot for unloading.
                self._return_loaded_trucks_if_needed(session, risk_cfg, now)

    def _return_loaded_trucks_if_needed(
        self, session: Session, risk_cfg: RiskConfig, now: datetime
    ) -> None:
        """Return loaded IDLE trucks to depot if they cannot fit any eligible target."""
        loaded_idle = session.scalars(
            select(SimulatedTruck).where(
                SimulatedTruck.state == "IDLE",
                SimulatedTruck.current_load > 0.0,
            )
        ).all()
        if not loaded_idle:
            return

        queue = build_unified_queue(
            session,
            sim_cfg=self._sim_cfg,
            risk_cfg=risk_cfg,
            offline_timeout_seconds=self._settings.bin_offline_timeout_seconds,
            now=now,
        )
        eligible_fills = [
            (q.fill_percent if q.fill_percent is not None else 50.0)
            for q in queue
            if q.eligible_for_dispatch
            and q.priority_score is not None
            and q.priority_score >= risk_cfg.priority_thresholds.medium
        ]
        if not eligible_fills:
            return

        min_needed = min(eligible_fills)
        graph = RoadGraph(self._sim_cfg.road_network)
        changed = False
        for truck in loaded_idle:
            remaining = truck.capacity - truck.current_load
            if remaining < min_needed or remaining <= 1e-6:
                waypoints, _ = graph.shortest_path(
                    truck.current_node_id, self._sim_cfg.depot.node_id
                )
                truck.state = "RETURNING"
                truck.route_json = json.dumps([w.model_dump() for w in waypoints])
                truck.route_index = 0
                truck.segment_progress = 0.0
                truck.updated_at = now
                changed = True
        if changed:
            session.commit()

    def _advance_trucks(
        self,
        session: Session,
        risk_cfg: RiskConfig,
        dt: float,
        now: datetime,
    ) -> None:
        trucks = session.scalars(
            select(SimulatedTruck).order_by(SimulatedTruck.truck_id.asc())
        ).all()
        graph = RoadGraph(self._sim_cfg.road_network)
        step_dist = self._sim_cfg.truck_speed_units_per_sec * self._speed * dt

        for truck in trucks:
            if truck.state in ("IDLE", "AWAITING_MANUAL_COLLECTION"):
                continue

            if truck.state == "COLLECTING":
                self._complete_simulated_collection(session, truck, risk_cfg, graph, now)
                continue

            if truck.state == "UNLOADING":
                truck.current_load = 0.0
                truck.state = "IDLE"
                truck.route_json = "[]"
                truck.route_index = 0
                truck.segment_progress = 0.0
                truck.updated_at = now
                continue

            if truck.state in ("EN_ROUTE", "RETURNING", "DISPATCHED"):
                arrived = self._move_along_route(truck, step_dist)
                truck.updated_at = now
                if not arrived:
                    continue

                if truck.state == "RETURNING":
                    truck.state = "UNLOADING"
                    truck.current_node_id = self._sim_cfg.depot.node_id
                    truck.x = self._sim_cfg.depot.x
                    truck.y = self._sim_cfg.depot.y
                    continue

                # Arrived at target bin
                if truck.assigned_event_id is not None:
                    ev = session.scalar(
                        select(CollectionEvent).where(
                            CollectionEvent.id == truck.assigned_event_id
                        )
                    )
                    if ev is not None:
                        ev.arrival_at = now
                        if ev.bin_type == "physical":
                            ev.status = "awaiting_manual_collection"
                            ev.notes = (
                                "Simulated truck arrived at physical bin location; "
                                "awaiting manual collection confirmation or telemetry drop."
                            )
                            truck.state = "AWAITING_MANUAL_COLLECTION"
                            continue
                        ev.status = "collecting"
                truck.state = "COLLECTING"

        session.commit()

    def _move_along_route(self, truck: SimulatedTruck, remaining_dist: float) -> bool:
        """Advance truck along waypoint segments. Returns True on arrival."""
        waypoints = json.loads(truck.route_json or "[]")
        if len(waypoints) <= 1 or truck.route_index >= len(waypoints) - 1:
            if waypoints:
                last = waypoints[-1]
                truck.x = float(last["x"])
                truck.y = float(last["y"])
                truck.current_node_id = str(last["node_id"])
            return True

        while remaining_dist > 0 and truck.route_index < len(waypoints) - 1:
            p0 = waypoints[truck.route_index]
            p1 = waypoints[truck.route_index + 1]
            seg_len = math.hypot(p1["x"] - p0["x"], p1["y"] - p0["y"])
            if seg_len <= 1e-6:
                truck.route_index += 1
                truck.segment_progress = 0.0
                truck.current_node_id = str(p1["node_id"])
                continue

            dist_left_in_seg = seg_len * (1.0 - truck.segment_progress)
            if remaining_dist >= dist_left_in_seg:
                remaining_dist -= dist_left_in_seg
                truck.route_index += 1
                truck.segment_progress = 0.0
                truck.x = float(p1["x"])
                truck.y = float(p1["y"])
                truck.current_node_id = str(p1["node_id"])
            else:
                truck.segment_progress += remaining_dist / seg_len
                truck.x = float(p0["x"] + (p1["x"] - p0["x"]) * truck.segment_progress)
                truck.y = float(p0["y"] + (p1["y"] - p0["y"]) * truck.segment_progress)
                remaining_dist = 0.0

        return truck.route_index >= len(waypoints) - 1

    def _complete_simulated_collection(
        self,
        session: Session,
        truck: SimulatedTruck,
        risk_cfg: RiskConfig,
        graph: RoadGraph,
        now: datetime,
    ) -> None:
        bin_id = truck.assigned_bin_id
        ev = (
            session.scalar(
                select(CollectionEvent).where(CollectionEvent.id == truck.assigned_event_id)
            )
            if truck.assigned_event_id is not None
            else None
        )

        collected_qty = 0.0
        fill_after: float | None = None
        remaining_capacity = max(0.0, truck.capacity - truck.current_load)
        if bin_id is not None:
            sb = session.scalar(select(SimulatedBin).where(SimulatedBin.bin_id == bin_id))
            if sb is not None:
                # Conservation of waste: never collect more than remaining truck capacity,
                # and never silently discard excess waste via clamping.
                collected_qty = round(min(sb.fill_percent, remaining_capacity), 2)
                sb.fill_percent = round(max(0.0, sb.fill_percent - collected_qty), 2)
                fill_after = sb.fill_percent
                if sb.fill_percent < 10.0:
                    sb.gas_relative_percent = round(
                        max(0.0, sb.gas_relative_percent * 0.25), 2
                    )
                sb.last_collection_at = now
                risk_lvl, prio_score, prio_lvl = _compute_simulated_metrics(
                    sb.fill_percent,
                    sb.gas_relative_percent,
                    sb.temperature_c,
                    sb.humidity,
                    risk_cfg,
                )
                sb.risk_level = risk_lvl
                sb.priority_score = prio_score
                sb.priority_level = prio_lvl
                sb.updated_at = now
                sync_simulated_alerts(session, sb, risk_cfg, now)

        if ev is not None:
            ev.status = "completed"
            ev.completion_method = "simulated_auto"
            ev.completion_at = now
            ev.fill_after = fill_after

        truck.current_load = round(truck.current_load + collected_qty, 2)
        if collected_qty > 0.0:
            truck.collection_count += 1
        truck.assigned_bin_id = None
        truck.assigned_event_id = None
        truck.updated_at = now

        if (
            truck.current_load >= truck.capacity * self._sim_cfg.depot_return_load_ratio
            or (truck.capacity - truck.current_load) <= 1e-6
        ):
            waypoints, _ = graph.shortest_path(
                truck.current_node_id, self._sim_cfg.depot.node_id
            )
            truck.state = "RETURNING"
            truck.route_json = json.dumps([w.model_dump() for w in waypoints])
            truck.route_index = 0
            truck.segment_progress = 0.0
        else:
            truck.state = "IDLE"
            truck.route_json = "[]"
            truck.route_index = 0
            truck.segment_progress = 0.0
