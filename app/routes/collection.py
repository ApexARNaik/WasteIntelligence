"""Collection queue, event history, physical confirmation, and risk config display."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.config import RiskConfig, Settings, get_settings, load_risk_config
from app.database import get_db
from app.schemas import (
    CollectionConfirmIn,
    CollectionEventOut,
    UnifiedQueueItemOut,
)
from app.services.collection_service import (
    confirm_physical_collection,
    list_collection_events,
)
from app.services.fleet_service import build_unified_queue

router = APIRouter(prefix="/api", tags=["collection"])


@router.get("/collection/queue", response_model=list[UnifiedQueueItemOut])
def get_unified_collection_queue(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[UnifiedQueueItemOut]:
    """Return unified collection priority queue across physical and simulated bins."""
    engine = getattr(request.app.state, "simulation_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Simulation engine is not initialized",
        )
    risk_cfg = load_risk_config(settings.risk_config_path)
    return build_unified_queue(
        db,
        sim_cfg=engine.sim_config,
        risk_cfg=risk_cfg,
        offline_timeout_seconds=settings.bin_offline_timeout_seconds,
    )


@router.get("/collection/events", response_model=list[CollectionEventOut])
def get_collection_events(
    bin_id: str | None = Query(default=None),
    bin_type: Literal["physical", "simulated"] | None = Query(default=None),
    event_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[CollectionEventOut]:
    """List collection event history."""
    if limit > settings.max_query_limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"limit cannot exceed {settings.max_query_limit}",
        )
    rows = list_collection_events(
        db,
        bin_id=bin_id,
        bin_type=bin_type,
        status=event_status,
        limit=limit,
        offset=offset,
    )
    return [CollectionEventOut.model_validate(r) for r in rows]


@router.post(
    "/collection/events/{event_id}/confirm",
    response_model=CollectionEventOut,
)
def confirm_collection_event(
    event_id: int,
    payload: CollectionConfirmIn,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CollectionEventOut:
    """Confirm manual emptying of a physical bin without fabricating telemetry."""
    engine = getattr(request.app.state, "simulation_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Simulation engine is not initialized",
        )
    try:
        ev = confirm_physical_collection(
            db,
            event_id=event_id,
            offline_timeout_seconds=settings.bin_offline_timeout_seconds,
            sim_cfg=engine.sim_config,
            notes=payload.notes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return CollectionEventOut.model_validate(ev)


@router.get("/config/risk", response_model=RiskConfig)
def get_risk_configuration(
    settings: Settings = Depends(get_settings),
) -> RiskConfig:
    """Return active experimental threshold and priority weight configuration."""
    return load_risk_config(settings.risk_config_path)
