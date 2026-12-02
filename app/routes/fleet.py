"""Simulated fleet status and truck dispatch endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings, load_risk_config
from app.database import get_db
from app.models import SimulatedTruck
from app.schemas import CollectionEventOut, DispatchRequestIn, SimulatedTruckOut
from app.services.fleet_service import dispatch_truck, serialize_truck

router = APIRouter(prefix="/api/fleet", tags=["fleet"])


@router.get("/trucks", response_model=list[SimulatedTruckOut])
def list_trucks(db: Session = Depends(get_db)) -> list[SimulatedTruckOut]:
    """List simulated collection trucks and their current state/route."""
    trucks = db.scalars(
        select(SimulatedTruck).order_by(SimulatedTruck.truck_id.asc())
    ).all()
    return [serialize_truck(t) for t in trucks]


@router.post("/dispatch", response_model=CollectionEventOut)
def manual_dispatch(
    payload: DispatchRequestIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CollectionEventOut:
    """Manually dispatch an available truck to a target or highest-priority eligible bin."""
    engine = getattr(request.app.state, "simulation_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Simulation engine is not initialized",
        )
    risk_cfg = load_risk_config(settings.risk_config_path)

    try:
        event = dispatch_truck(
            db,
            sim_cfg=engine.sim_config,
            risk_cfg=risk_cfg,
            offline_timeout_seconds=settings.bin_offline_timeout_seconds,
            bin_id=payload.bin_id,
            truck_id=payload.truck_id,
            min_priority_score=0.0,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No available truck or eligible target bin for dispatch",
        )
    return CollectionEventOut.model_validate(event)
