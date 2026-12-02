"""Telemetry query and descriptive statistics endpoints."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.schemas import (
    CommunicationStatsResponse,
    OverviewStatsResponse,
    PaginatedTelemetryResponse,
)
from app.services.bin_service import (
    get_communication_stats,
    get_overview_stats,
    query_telemetry,
)

router = APIRouter(prefix="/api", tags=["telemetry", "stats"])


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/telemetry", response_model=PaginatedTelemetryResponse)
def list_telemetry(
    bin_id: str | None = Query(default=None),
    transport: Literal["wifi", "lora"] | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    include_synthetic: bool = Query(default=False),
    limit: int = Query(default=100, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedTelemetryResponse:
    """List historical telemetry records with optional filters and pagination."""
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

    return query_telemetry(
        session=db,
        bin_id=bin_id,
        transport=transport,
        start=start_utc,
        end=end_utc,
        include_synthetic=include_synthetic,
        limit=limit,
        offset=offset,
    )


@router.get("/stats/communication", response_model=CommunicationStatsResponse)
def communication_stats(
    db: Session = Depends(get_db),
) -> CommunicationStatsResponse:
    """Return received-packet communication statistics across Wi-Fi and LoRa."""
    return get_communication_stats(session=db)


@router.get("/stats/overview", response_model=OverviewStatsResponse)
def overview_stats(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OverviewStatsResponse:
    """Return descriptive fleet overview statistics."""
    return get_overview_stats(
        session=db,
        offline_timeout_seconds=settings.bin_offline_timeout_seconds,
        fill_threshold_percent=settings.overview_fill_threshold_percent,
    )
