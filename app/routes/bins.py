"""Bin status, detail, latest telemetry, and per-bin history endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import Bin
from app.schemas import (
    BinDetailResponse,
    BinSummary,
    LatestTelemetryResponse,
    PaginatedTelemetryResponse,
)
from app.services.bin_service import (
    get_bin_detail,
    get_latest_telemetry,
    list_bins_summary,
    query_telemetry,
)

router = APIRouter(prefix="/api/bins", tags=["bins"])


@router.get("", response_model=list[BinSummary])
def list_bins(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[BinSummary]:
    """List all registered bins with dynamic online/offline status and latest values."""
    return list_bins_summary(
        session=db,
        offline_timeout_seconds=settings.bin_offline_timeout_seconds,
    )


@router.get("/{bin_id}", response_model=BinDetailResponse)
def get_bin(
    bin_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BinDetailResponse:
    """Get configuration and latest telemetry for a specific bin."""
    detail = get_bin_detail(
        session=db,
        bin_id=bin_id,
        offline_timeout_seconds=settings.bin_offline_timeout_seconds,
    )
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bin '{bin_id}' not found",
        )
    return detail


@router.get("/{bin_id}/latest", response_model=LatestTelemetryResponse)
def get_bin_latest_telemetry(
    bin_id: str,
    db: Session = Depends(get_db),
) -> LatestTelemetryResponse:
    """Get the most recent telemetry reading for a specific bin."""
    latest = get_latest_telemetry(session=db, bin_id=bin_id)
    if latest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bin '{bin_id}' not found",
        )
    return latest


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/{bin_id}/history", response_model=PaginatedTelemetryResponse)
def get_bin_history(
    bin_id: str,
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    include_synthetic: bool = Query(default=False),
    limit: int = Query(default=100, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedTelemetryResponse:
    """Get paginated historical telemetry for a specific bin."""
    if limit > settings.max_query_limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"limit cannot exceed {settings.max_query_limit}",
        )
    start_utc = _normalize_utc(start) if start is not None else None
    end_utc = _normalize_utc(end) if end is not None else None
    if start_utc is not None and end_utc is not None and start_utc > end_utc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="'start' must be earlier than or equal to 'end'",
        )

    exists = db.scalar(select(Bin.id).where(Bin.bin_id == bin_id))
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bin '{bin_id}' not found",
        )

    return query_telemetry(
        session=db,
        bin_id=bin_id,
        start=start_utc,
        end=end_utc,
        include_synthetic=include_synthetic,
        limit=limit,
        offset=offset,
    )
