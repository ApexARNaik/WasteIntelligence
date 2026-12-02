"""Simulation control, state inspection, and simulated-bin adjustment endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings, load_risk_config
from app.database import get_db
from app.models import SimulatedAlert, SimulatedBin, SimulatedTruck
from app.schemas import (
    CityEdgeOut,
    CityNodeOut,
    PhysicalBinMapLocationOut,
    SimulatedAlertOut,
    SimulatedBinOut,
    SimulatedBinUpdateIn,
    SimulationSettingsUpdateIn,
    SimulationStateOut,
)
from app.services.fleet_service import build_unified_queue, serialize_truck
from app.services.simulation_engine import (
    SimulationEngine,
    _compute_simulated_metrics,
    sync_simulated_alerts,
)

router = APIRouter(prefix="/api/simulation", tags=["simulation"])


def _get_engine(request: Request) -> SimulationEngine:
    engine = getattr(request.app.state, "simulation_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Simulation engine is not initialized",
        )
    return engine


def _build_state_response(
    engine: SimulationEngine,
    db: Session,
    settings: Settings,
) -> SimulationStateOut:
    cfg = engine.sim_config
    risk_cfg = load_risk_config(settings.risk_config_path)

    sim_bins = db.scalars(
        select(SimulatedBin).order_by(SimulatedBin.bin_id.asc())
    ).all()
    trucks = db.scalars(
        select(SimulatedTruck).order_by(SimulatedTruck.truck_id.asc())
    ).all()
    sim_alerts = db.scalars(
        select(SimulatedAlert)
        .order_by(SimulatedAlert.updated_at.desc(), SimulatedAlert.id.desc())
        .limit(100)
    ).all()

    road_nodes = [
        CityNodeOut(node_id=nid, x=n.x, y=n.y, label=n.label)
        for nid, n in cfg.road_network.nodes.items()
    ]
    road_edges = [
        CityEdgeOut(from_node=u, to_node=v) for u, v in cfg.road_network.edges
    ]
    phys_locs = [
        PhysicalBinMapLocationOut(
            bin_id=bid, sector=loc.sector, node_id=loc.node_id, x=loc.x, y=loc.y
        )
        for bid, loc in cfg.physical_bin_locations.items()
    ]
    queue = build_unified_queue(
        db,
        sim_cfg=cfg,
        risk_cfg=risk_cfg,
        offline_timeout_seconds=settings.bin_offline_timeout_seconds,
    )
    active_missions = sum(
        1 for t in trucks if t.state not in ("IDLE",)
    )

    return SimulationStateOut(
        running=engine.running,
        speed=engine.speed,
        auto_dispatch=engine.auto_dispatch,
        tick_count=engine.tick_count,
        seed=cfg.seed,
        depot=CityNodeOut(
            node_id=cfg.depot.node_id,
            x=cfg.depot.x,
            y=cfg.depot.y,
            label=cfg.depot.name,
        ),
        road_nodes=road_nodes,
        road_edges=road_edges,
        physical_locations=phys_locs,
        simulated_bins=[SimulatedBinOut.model_validate(b) for b in sim_bins],
        trucks=[serialize_truck(t) for t in trucks],
        simulated_alerts=[SimulatedAlertOut.model_validate(a) for a in sim_alerts],
        unified_queue=queue,
        active_missions_count=active_missions,
    )


@router.get("/state", response_model=SimulationStateOut)
def get_simulation_state(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulationStateOut:
    """Return full simulation snapshot including virtual city, bins, trucks, and alerts."""
    engine = _get_engine(request)
    return _build_state_response(engine, db, settings)


@router.post("/start", response_model=SimulationStateOut)
def start_simulation(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulationStateOut:
    """Start the simulation tick loop."""
    engine = _get_engine(request)
    engine.start()
    return _build_state_response(engine, db, settings)


@router.post("/pause", response_model=SimulationStateOut)
def pause_simulation(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulationStateOut:
    """Pause the simulation tick loop."""
    engine = _get_engine(request)
    engine.pause()
    return _build_state_response(engine, db, settings)


@router.post("/reset", response_model=SimulationStateOut)
def reset_simulation(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulationStateOut:
    """Reset simulated bins, trucks, alerts, and simulated events (never real data)."""
    engine = _get_engine(request)
    engine.reset()
    return _build_state_response(engine, db, settings)


@router.patch("/settings", response_model=SimulationStateOut)
def update_simulation_settings(
    payload: SimulationSettingsUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulationStateOut:
    """Update simulation speed and automatic dispatch toggle."""
    engine = _get_engine(request)
    engine.update_settings(speed=payload.speed, auto_dispatch=payload.auto_dispatch)
    return _build_state_response(engine, db, settings)


@router.patch("/bins/{bin_id}", response_model=SimulatedBinOut)
def update_simulated_bin(
    bin_id: str,
    payload: SimulatedBinUpdateIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulatedBinOut:
    """Manually adjust a simulated bin's fill, gas, environment, or trigger high risk."""
    sb = db.scalar(select(SimulatedBin).where(SimulatedBin.bin_id == bin_id))
    if sb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Simulated bin '{bin_id}' not found",
        )

    risk_cfg = load_risk_config(settings.risk_config_path)
    now = datetime.now(timezone.utc)

    if payload.trigger_high_risk:
        sb.fill_percent = 88.0 if payload.fill_percent is None else payload.fill_percent
        sb.gas_relative_percent = (
            65.0
            if payload.gas_relative_percent is None
            else payload.gas_relative_percent
        )
        sb.temperature_c = 36.0 if payload.temperature_c is None else payload.temperature_c
        sb.humidity = 82.0 if payload.humidity is None else payload.humidity
    else:
        if payload.fill_percent is not None:
            sb.fill_percent = payload.fill_percent
        if payload.gas_relative_percent is not None:
            sb.gas_relative_percent = payload.gas_relative_percent
        if payload.temperature_c is not None:
            sb.temperature_c = payload.temperature_c
        if payload.humidity is not None:
            sb.humidity = payload.humidity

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
    sync_simulated_alerts(db, sb, risk_cfg, now)
    db.commit()
    db.refresh(sb)
    return SimulatedBinOut.model_validate(sb)
