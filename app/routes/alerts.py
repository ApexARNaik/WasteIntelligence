"""Alert query endpoints for fleet-wide and per-bin persistent alerts."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import Bin
from app.schemas import AlertOut
from app.services.alert_service import query_alerts, sync_offline_alerts

router = APIRouter(prefix="/api", tags=["alerts"])


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    bin_id: str | None = Query(default=None),
    alert_status: Literal["active", "resolved"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=100, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[AlertOut]:
    """List persistent alerts across all bins with optional filters."""
    if limit > settings.max_query_limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"limit cannot exceed {settings.max_query_limit}",
        )
    sync_offline_alerts(db, settings.bin_offline_timeout_seconds)
    rows = query_alerts(
        db,
        bin_id=bin_id,
        status=alert_status,
        limit=limit,
        offset=offset,
    )
    return [AlertOut.model_validate(r) for r in rows]


@router.get("/bins/{bin_id}/alerts", response_model=list[AlertOut])
def get_bin_alerts(
    bin_id: str,
    alert_status: Literal["active", "resolved"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=100, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[AlertOut]:
    """List persistent alerts for a specific bin."""
    if limit > settings.max_query_limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"limit cannot exceed {settings.max_query_limit}",
        )
    exists = db.scalar(select(Bin.id).where(Bin.bin_id == bin_id))
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bin '{bin_id}' not found",
        )
    sync_offline_alerts(db, settings.bin_offline_timeout_seconds)
    rows = query_alerts(
        db,
        bin_id=bin_id,
        status=alert_status,
        limit=limit,
        offset=offset,
    )
    return [AlertOut.model_validate(r) for r in rows]
