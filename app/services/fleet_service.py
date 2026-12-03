"""Unified collection queue ranking and simulated truck dispatch logic."""

from datetime import datetime, timezone
import json

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import RiskConfig, SimulationConfig
from app.models import (
    Bin,
    BinCalibration,
    CollectionEvent,
    SimulatedBin,
    SimulatedTruck,
)
from app.schemas import SimulatedTruckOut, UnifiedQueueItemOut
from app.services.bin_service import compute_bin_status
from app.services.priority_engine import evaluate_bin_priority
from app.services.risk_engine import evaluate_bin_risk
from app.services.routing import RoadGraph


def serialize_truck(truck: SimulatedTruck) -> SimulatedTruckOut:
    """Convert ORM SimulatedTruck to Pydantic response with parsed route waypoints."""
    try:
        raw_route = json.loads(truck.route_json or "[]")
    except json.JSONDecodeError:
        raw_route = []
    return SimulatedTruckOut(
        truck_id=truck.truck_id,
        name=truck.name,
        x=round(truck.x, 2),
        y=round(truck.y, 2),
        current_node_id=truck.current_node_id,
        capacity=truck.capacity,
        current_load=round(truck.current_load, 2),
        state=truck.state,  # type: ignore[arg-type]
        assigned_bin_id=truck.assigned_bin_id,
        assigned_event_id=truck.assigned_event_id,
        route=raw_route,
        route_index=truck.route_index,
        collection_count=truck.collection_count,
        updated_at=truck.updated_at,
    )


def build_unified_queue(
    session: Session,
    *,
    sim_cfg: SimulationConfig,
    risk_cfg: RiskConfig,
    offline_timeout_seconds: int,
    now: datetime | None = None,
) -> list[UnifiedQueueItemOut]:
    """Rank eligible physical and simulated bins descending by priority score."""
    ref_now = now or datetime.now(timezone.utc)
    trucks = session.scalars(select(SimulatedTruck)).all()
    assigned_map: dict[str, str] = {
        t.assigned_bin_id: t.truck_id
        for t in trucks
        if t.assigned_bin_id is not None
    }
    pending_physical_events = {
        ev.bin_id: ev
        for ev in session.scalars(
            select(CollectionEvent).where(
                CollectionEvent.status == "awaiting_manual_collection"
            )
        ).all()
    }

    calibrations = {
        c.bin_id: c for c in session.scalars(select(BinCalibration)).all()
    }
    physical_bins = session.scalars(
        select(Bin)
        .options(joinedload(Bin.latest_telemetry))
        .where(Bin.is_physical.is_(True))
        .order_by(Bin.bin_id.asc())
    ).all()

    items: list[UnifiedQueueItemOut] = []

    for b in physical_bins:
        bin_status = compute_bin_status(
            b.last_seen_at, offline_timeout_seconds, now=ref_now
        )
        is_offline = bin_status == "offline"
        cal = calibrations.get(b.bin_id)
        risk = evaluate_bin_risk(
            b, b.latest_telemetry, cal, risk_cfg, is_stale=is_offline, now=ref_now
        )
        prio = evaluate_bin_priority(
            b, b.latest_telemetry, cal, risk_cfg, is_offline=is_offline, now=ref_now
        )
        loc = sim_cfg.physical_bin_locations.get(b.bin_id)
        assigned_truck = assigned_map.get(b.bin_id)
        pending_ev = pending_physical_events.get(b.bin_id)

        eligible = True
        reason: str | None = None
        if is_offline:
            eligible = False
            reason = "Physical bin is offline"
        elif not prio.is_complete or prio.priority_score is None:
            eligible = False
            reason = f"Priority score unavailable ({', '.join(prio.missing_fields)})"
        elif pending_ev is not None:
            eligible = False
            reason = "Awaiting manual collection confirmation"
        elif assigned_truck is not None:
            eligible = False
            reason = f"Already assigned to {assigned_truck}"

        collection_status = (
            "awaiting_manual_collection"
            if pending_ev is not None
            else ("assigned" if assigned_truck else ("offline" if is_offline else "queued"))
        )

        items.append(
            UnifiedQueueItemOut(
                rank=None,
                bin_id=b.bin_id,
                bin_type="physical",
                sector=loc.sector if loc else b.location,
                eligible_for_dispatch=eligible,
                ineligible_reason=reason,
                priority_score=prio.priority_score,
                priority_level=prio.priority_level,
                fill_percent=b.latest_telemetry.fill_percent if b.latest_telemetry else None,
                risk_level=risk.risk_level,
                status=bin_status,
                assigned_truck_id=assigned_truck,
                collection_status=collection_status,
            )
        )

    sim_bins = session.scalars(
        select(SimulatedBin).order_by(SimulatedBin.bin_id.asc())
    ).all()
    for sb in sim_bins:
        assigned_truck = assigned_map.get(sb.bin_id)
        eligible = assigned_truck is None
        reason = f"Already assigned to {assigned_truck}" if assigned_truck else None
        items.append(
            UnifiedQueueItemOut(
                rank=None,
                bin_id=sb.bin_id,
                bin_type="simulated",
                sector=sb.sector,
                eligible_for_dispatch=eligible,
                ineligible_reason=reason,
                priority_score=sb.priority_score,
                priority_level=sb.priority_level,  # type: ignore[arg-type]
                fill_percent=sb.fill_percent,
                risk_level=sb.risk_level,  # type: ignore[arg-type]
                status="simulated",
                assigned_truck_id=assigned_truck,
                collection_status="assigned" if assigned_truck else "queued",
            )
        )

    eligible_items = [i for i in items if i.eligible_for_dispatch]
    eligible_items.sort(key=lambda x: x.priority_score or -1.0, reverse=True)
    for idx, item in enumerate(eligible_items, start=1):
        item.rank = idx

    ineligible_items = [i for i in items if not i.eligible_for_dispatch]
    ineligible_items.sort(key=lambda x: (x.priority_score is None, -(x.priority_score or 0.0)))

    return eligible_items + ineligible_items


def _target_node_for_bin(
    session: Session, bin_id: str, sim_cfg: SimulationConfig
) -> tuple[str, str, float | None]:
    """Return (bin_type, road_node_id, fill_before) for a physical or simulated bin."""
    if bin_id in sim_cfg.physical_bin_locations:
        b = session.scalar(
            select(Bin).options(joinedload(Bin.latest_telemetry)).where(Bin.bin_id == bin_id)
        )
        if b is None:
            raise LookupError(f"Physical bin '{bin_id}' not found")
        loc = sim_cfg.physical_bin_locations[bin_id]
        fill_val = b.latest_telemetry.fill_percent if b.latest_telemetry else None
        return "physical", loc.node_id, fill_val

    sb = session.scalar(select(SimulatedBin).where(SimulatedBin.bin_id == bin_id))
    if sb is None:
        raise LookupError(f"Bin '{bin_id}' not found")
    return "simulated", sb.node_id, sb.fill_percent


def dispatch_truck(
    session: Session,
    *,
    sim_cfg: SimulationConfig,
    risk_cfg: RiskConfig,
    offline_timeout_seconds: int,
    bin_id: str | None = None,
    truck_id: str | None = None,
    min_priority_score: float = 0.0,
    now: datetime | None = None,
) -> CollectionEvent | None:
    """Assign an available truck to an eligible bin using shortest-path distance."""
    ref_now = now or datetime.now(timezone.utc)
    queue = build_unified_queue(
        session,
        sim_cfg=sim_cfg,
        risk_cfg=risk_cfg,
        offline_timeout_seconds=offline_timeout_seconds,
        now=ref_now,
    )

    if bin_id is not None:
        matches = [q for q in queue if q.bin_id == bin_id]
        if not matches:
            raise LookupError(f"Bin '{bin_id}' not found")
        target = matches[0]
        if not target.eligible_for_dispatch:
            raise ValueError(
                target.ineligible_reason or f"Bin '{bin_id}' is not eligible for dispatch"
            )
    else:
        eligible = [
            q
            for q in queue
            if q.eligible_for_dispatch
            and q.priority_score is not None
            and q.priority_score >= min_priority_score
        ]
        if not eligible:
            return None
        target = eligible[0]

    available_trucks = session.scalars(
        select(SimulatedTruck)
        .where(SimulatedTruck.state == "IDLE")
        .order_by(SimulatedTruck.truck_id.asc())
    ).all()
    if truck_id is not None:
        available_trucks = [t for t in available_trucks if t.truck_id == truck_id]
        if not available_trucks:
            existing_truck = session.scalar(
                select(SimulatedTruck).where(SimulatedTruck.truck_id == truck_id)
            )
            if existing_truck is None:
                raise LookupError(f"Truck '{truck_id}' not found")
            raise ValueError(
                f"Truck '{truck_id}' is not IDLE (current state: {existing_truck.state})"
            )

    est_fill = target.fill_percent if target.fill_percent is not None else 50.0
    capable_trucks = [
        t
        for t in available_trucks
        if (t.capacity - t.current_load) >= est_fill and (t.capacity - t.current_load) > 0.0
    ]
    if not capable_trucks:
        return None

    bin_type, target_node, fill_before = _target_node_for_bin(
        session, target.bin_id, sim_cfg
    )
    graph = RoadGraph(sim_cfg.road_network)

    best_truck: SimulatedTruck | None = None
    best_waypoints = []
    best_distance = float("inf")
    for t in capable_trucks:
        start_node = (
            t.current_node_id
            if t.current_node_id in graph.nodes
            else graph.nearest_node_id(t.x, t.y)
        )
        waypoints, dist = graph.shortest_path(start_node, target_node)
        if dist < best_distance:
            best_distance = dist
            best_truck = t
            best_waypoints = waypoints

    if best_truck is None:
        return None

    event = CollectionEvent(
        bin_id=target.bin_id,
        truck_id=best_truck.truck_id,
        bin_type=bin_type,
        dispatch_at=ref_now,
        fill_before=fill_before,
        status="en_route",
        notes=(
            f"Dispatched {best_truck.truck_id} to {bin_type} bin {target.bin_id} "
            f"(shortest road path distance {best_distance:.1f} units)."
        ),
    )
    session.add(event)
    session.flush()

    best_truck.state = "EN_ROUTE"
    best_truck.assigned_bin_id = target.bin_id
    best_truck.assigned_event_id = event.id
    best_truck.route_json = json.dumps([w.model_dump() for w in best_waypoints])
    best_truck.route_index = 0
    best_truck.segment_progress = 0.0
    best_truck.updated_at = ref_now

    session.commit()
    session.refresh(event)
    return event
