"""Collection event persistence, manual physical confirmation, and telemetry detection."""

from datetime import datetime, timezone
import json

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import SimulationConfig
from app.models import Bin, CollectionEvent, SimulatedTruck
from app.services.bin_service import compute_bin_status
from app.services.routing import RoadGraph


def list_collection_events(
    session: Session,
    *,
    bin_id: str | None = None,
    bin_type: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[CollectionEvent]:
    """Query collection event history ordered most-recent first."""
    stmt = select(CollectionEvent)
    if bin_id is not None:
        stmt = stmt.where(CollectionEvent.bin_id == bin_id)
    if bin_type is not None:
        stmt = stmt.where(CollectionEvent.bin_type == bin_type)
    if status is not None:
        stmt = stmt.where(CollectionEvent.status == status)
    stmt = (
        stmt.order_by(CollectionEvent.dispatch_at.desc(), CollectionEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(stmt).all())


def _release_truck_after_physical_confirmation(
    session: Session,
    event: CollectionEvent,
    sim_cfg: SimulationConfig,
    now: datetime,
) -> None:
    """Release truck waiting on physical manual confirmation."""
    truck = session.scalar(
        select(SimulatedTruck).where(SimulatedTruck.assigned_event_id == event.id)
    )
    if truck is None:
        return

    truck.assigned_bin_id = None
    truck.assigned_event_id = None
    truck.updated_at = now
    if truck.current_load > 0:
        graph = RoadGraph(sim_cfg.road_network)
        waypoints, _ = graph.shortest_path(truck.current_node_id, sim_cfg.depot.node_id)
        truck.state = "RETURNING"
        truck.route_json = json.dumps([w.model_dump() for w in waypoints])
        truck.route_index = 0
        truck.segment_progress = 0.0
    else:
        truck.state = "IDLE"
        truck.route_json = "[]"
        truck.route_index = 0
        truck.segment_progress = 0.0


def confirm_physical_collection(
    session: Session,
    event_id: int,
    *,
    offline_timeout_seconds: int,
    sim_cfg: SimulationConfig,
    notes: str | None = None,
    now: datetime | None = None,
) -> CollectionEvent:
    """Confirm manual collection of a physical bin without fabricating telemetry."""
    ref_now = now or datetime.now(timezone.utc)
    event = session.scalar(select(CollectionEvent).where(CollectionEvent.id == event_id))
    if event is None:
        raise LookupError(f"Collection event {event_id} not found")
    if event.bin_type != "physical":
        raise ValueError("Manual confirmation is only applicable to physical bin events")
    if event.status == "completed":
        return event
    if event.status != "awaiting_manual_collection":
        raise ValueError(
            f"Collection event {event_id} cannot be confirmed in status '{event.status}' "
            "(must be 'awaiting_manual_collection')"
        )

    bin_obj = session.scalar(
        select(Bin).options(joinedload(Bin.latest_telemetry)).where(Bin.bin_id == event.bin_id)
    )
    fill_after: float | None = None
    if bin_obj is not None and bin_obj.latest_telemetry is not None:
        status = compute_bin_status(
            bin_obj.last_seen_at, offline_timeout_seconds, now=ref_now
        )
        if status == "online":
            fill_after = bin_obj.latest_telemetry.fill_percent

    event.status = "completed"
    event.completion_method = "manual_confirmed"
    event.completion_at = ref_now
    event.arrival_at = event.arrival_at or ref_now
    event.fill_after = fill_after
    event.notes = notes or "Manually confirmed by operator; physical sensor values preserved."

    _release_truck_after_physical_confirmation(session, event, sim_cfg, ref_now)
    session.commit()
    session.refresh(event)
    return event


def check_physical_telemetry_emptied(
    session: Session,
    *,
    offline_timeout_seconds: int,
    sim_cfg: SimulationConfig,
    min_consecutive_readings: int = 3,
    min_fill_drop_percent: float = 20.0,
    max_post_collection_fill_percent: float = 35.0,
    now: datetime | None = None,
) -> list[CollectionEvent]:
    """Detect sustained decrease across >=3 distinct consecutive real readings after arrival."""
    from app.models import Telemetry

    ref_now = now or datetime.now(timezone.utc)
    pending = session.scalars(
        select(CollectionEvent).where(
            CollectionEvent.bin_type == "physical",
            CollectionEvent.status == "awaiting_manual_collection",
        )
    ).all()
    if not pending:
        return []

    completed: list[CollectionEvent] = []
    for event in pending:
        if event.arrival_at is None or event.fill_before is None:
            continue

        bin_obj = session.scalar(select(Bin).where(Bin.bin_id == event.bin_id))
        if bin_obj is None:
            continue
        status = compute_bin_status(
            bin_obj.last_seen_at, offline_timeout_seconds, now=ref_now
        )
        if status != "online":
            continue

        # Query recent valid, real, non-synthetic telemetry received strictly after arrival
        recent_rows = session.scalars(
            select(Telemetry)
            .where(
                Telemetry.bin_id == event.bin_id,
                Telemetry.is_synthetic.is_(False),
                Telemetry.data_provenance == "real",
                Telemetry.fill_percent.is_not(None),
                Telemetry.ingested_at > event.arrival_at,
            )
            .order_by(Telemetry.ingested_at.desc(), Telemetry.id.desc())
            .limit(min_consecutive_readings)
        ).all()

        if len(recent_rows) < min_consecutive_readings:
            continue

        # Ensure all 3 are distinct records and all satisfy drop & post-collection thresholds
        distinct_ids = {r.id for r in recent_rows}
        if len(distinct_ids) < min_consecutive_readings:
            continue

        all_emptied = all(
            r.fill_percent is not None
            and (event.fill_before - r.fill_percent) >= min_fill_drop_percent
            and r.fill_percent <= max_post_collection_fill_percent
            for r in recent_rows
        )
        if not all_emptied:
            continue

        latest_fill = recent_rows[0].fill_percent
        event.status = "completed"
        event.completion_method = "telemetry_detected"
        event.completion_at = ref_now
        event.fill_after = latest_fill
        event.notes = (
            f"Detected sustained real fill drop across {min_consecutive_readings} consecutive "
            f"readings (from {event.fill_before:.1f}% to {latest_fill:.1f}%)."
        )
        _release_truck_after_physical_confirmation(session, event, sim_cfg, ref_now)
        completed.append(event)

    if completed:
        session.commit()
    return completed
