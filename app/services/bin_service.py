"""Query services for bins, telemetry history, and descriptive statistics."""

from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, joinedload

from app.config import load_risk_config
from app.models import Bin, Telemetry
from app.schemas import (
    BinCommunicationStats,
    BinDetailResponse,
    BinSummary,
    CommunicationStatsResponse,
    LatestTelemetryResponse,
    OverviewStatsResponse,
    PaginatedTelemetryResponse,
    TelemetryOut,
)
from app.services.calibration import get_bin_calibration
from app.services.priority_engine import evaluate_bin_priority
from app.services.risk_engine import evaluate_bin_risk


def compute_bin_status(
    last_seen_at: datetime | None,
    offline_timeout_seconds: int,
    now: datetime | None = None,
) -> Literal["online", "offline"]:
    """Determine dynamic online/offline status from last_seen_at and configured timeout."""
    if last_seen_at is None:
        return "offline"
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    seen = (
        last_seen_at.replace(tzinfo=timezone.utc)
        if last_seen_at.tzinfo is None
        else last_seen_at.astimezone(timezone.utc)
    )
    elapsed = (ref_now - seen).total_seconds()
    return "online" if elapsed <= offline_timeout_seconds else "offline"


def list_bins_summary(
    session: Session,
    offline_timeout_seconds: int,
    now: datetime | None = None,
) -> list[BinSummary]:
    """Return all registered bins with dynamic status and latest sensor values."""
    bins = session.scalars(
        select(Bin)
        .options(joinedload(Bin.latest_telemetry))
        .order_by(Bin.bin_id.asc())
    ).all()

    summaries: list[BinSummary] = []
    for b in bins:
        latest = b.latest_telemetry
        summaries.append(
            BinSummary(
                bin_id=b.bin_id,
                name=b.name,
                location=b.location,
                is_physical=b.is_physical,
                status=compute_bin_status(
                    b.last_seen_at, offline_timeout_seconds, now=now
                ),
                mq_type=b.mq_type,
                mq_type_confirmed=b.mq_type_confirmed,
                latest_fill_percent=latest.fill_percent if latest else None,
                latest_gas_raw=latest.gas_raw if latest else None,
                latest_temperature_c=latest.temperature_c if latest else None,
                latest_humidity=latest.humidity if latest else None,
                last_transport=b.last_transport,
                last_seen_at=b.last_seen_at,
            )
        )
    return summaries


def get_bin_detail(
    session: Session,
    bin_id: str,
    offline_timeout_seconds: int,
    now: datetime | None = None,
) -> BinDetailResponse | None:
    """Return detailed configuration and latest telemetry for one bin."""
    b = session.scalar(
        select(Bin)
        .options(joinedload(Bin.latest_telemetry))
        .where(Bin.bin_id == bin_id)
    )
    if b is None:
        return None

    bin_status = compute_bin_status(b.last_seen_at, offline_timeout_seconds, now=now)
    is_offline = bin_status == "offline"
    calibration = get_bin_calibration(session, b.bin_id)
    risk_cfg = load_risk_config()
    risk = evaluate_bin_risk(
        b,
        b.latest_telemetry,
        calibration,
        risk_cfg,
        is_stale=is_offline,
        now=now,
    )
    priority = evaluate_bin_priority(
        b,
        b.latest_telemetry,
        calibration,
        risk_cfg,
        is_offline=is_offline,
        now=now,
    )

    return BinDetailResponse(
        bin_id=b.bin_id,
        name=b.name,
        location=b.location,
        is_physical=b.is_physical,
        status=bin_status,
        mq_type=b.mq_type,
        mq_type_confirmed=b.mq_type_confirmed,
        empty_distance_cm=b.empty_distance_cm,
        full_distance_cm=b.full_distance_cm,
        last_transport=b.last_transport,
        last_seen_at=b.last_seen_at,
        created_at=b.created_at,
        updated_at=b.updated_at,
        latest_telemetry=(
            TelemetryOut.model_validate(b.latest_telemetry)
            if b.latest_telemetry is not None
            else None
        ),
        risk=risk,
        priority=priority,
    )


def get_latest_telemetry(
    session: Session,
    bin_id: str,
) -> LatestTelemetryResponse | None:
    """Return the latest telemetry for a bin, or None if the bin does not exist."""
    b = session.scalar(
        select(Bin)
        .options(joinedload(Bin.latest_telemetry))
        .where(Bin.bin_id == bin_id)
    )
    if b is None:
        return None

    return LatestTelemetryResponse(
        bin_id=b.bin_id,
        has_telemetry=b.latest_telemetry is not None,
        telemetry=(
            TelemetryOut.model_validate(b.latest_telemetry)
            if b.latest_telemetry is not None
            else None
        ),
    )


def query_telemetry(
    session: Session,
    *,
    bin_id: str | None = None,
    transport: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    include_synthetic: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> PaginatedTelemetryResponse:
    """Query historical telemetry with deterministic ordering and pagination."""
    conditions = []
    if not include_synthetic:
        conditions.append(Telemetry.is_synthetic.is_(False))
    if bin_id is not None:
        conditions.append(Telemetry.bin_id == bin_id)
    if transport is not None:
        conditions.append(Telemetry.transport == transport)
    if start is not None:
        start_utc = (
            start.replace(tzinfo=timezone.utc)
            if start.tzinfo is None
            else start.astimezone(timezone.utc)
        )
        conditions.append(Telemetry.ingested_at >= start_utc)
    if end is not None:
        end_utc = (
            end.replace(tzinfo=timezone.utc)
            if end.tzinfo is None
            else end.astimezone(timezone.utc)
        )
        conditions.append(Telemetry.ingested_at <= end_utc)

    count_stmt = select(func.count(Telemetry.id))
    data_stmt = select(Telemetry)
    if conditions:
        count_stmt = count_stmt.where(*conditions)
        data_stmt = data_stmt.where(*conditions)

    total = session.scalar(count_stmt) or 0
    rows = session.scalars(
        data_stmt.order_by(Telemetry.ingested_at.desc(), Telemetry.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return PaginatedTelemetryResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[TelemetryOut.model_validate(r) for r in rows],
    )


def get_communication_stats(session: Session) -> CommunicationStatsResponse:
    """Compute received-packet communication statistics across all bins."""
    totals = session.execute(
        select(
            func.count(Telemetry.id),
            func.coalesce(
                func.sum(case((Telemetry.transport == "wifi", 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(case((Telemetry.transport == "lora", 1), else_=0)), 0
            ),
            func.avg(
                case((Telemetry.transport == "lora", Telemetry.rssi_dbm), else_=None)
            ),
            func.avg(
                case((Telemetry.transport == "lora", Telemetry.snr_db), else_=None)
            ),
            func.max(Telemetry.ingested_at),
        )
    ).one()

    per_bin_counts = session.execute(
        select(
            Telemetry.bin_id,
            func.count(Telemetry.id),
            func.coalesce(
                func.sum(case((Telemetry.transport == "wifi", 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(case((Telemetry.transport == "lora", 1), else_=0)), 0
            ),
        ).group_by(Telemetry.bin_id)
    ).all()

    counts_map = {
        row[0]: (int(row[1]), int(row[2]), int(row[3])) for row in per_bin_counts
    }

    bins = session.scalars(select(Bin).order_by(Bin.bin_id.asc())).all()
    per_bin: list[BinCommunicationStats] = []
    for b in bins:
        total_p, wifi_p, lora_p = counts_map.get(b.bin_id, (0, 0, 0))
        per_bin.append(
            BinCommunicationStats(
                bin_id=b.bin_id,
                total_packets=total_p,
                wifi_packets=wifi_p,
                lora_packets=lora_p,
                latest_transport=b.last_transport,
                last_seen_at=b.last_seen_at,
            )
        )

    return CommunicationStatsResponse(
        total_received_packets=int(totals[0] or 0),
        wifi_packets=int(totals[1] or 0),
        lora_packets=int(totals[2] or 0),
        average_lora_rssi_dbm=round(float(totals[3]), 2) if totals[3] is not None else None,
        average_lora_snr_db=round(float(totals[4]), 2) if totals[4] is not None else None,
        last_successful_communication_at=totals[5],
        per_bin=per_bin,
    )


def get_overview_stats(
    session: Session,
    offline_timeout_seconds: int,
    fill_threshold_percent: float,
    now: datetime | None = None,
) -> OverviewStatsResponse:
    """Compute descriptive fleet overview statistics."""
    bins = session.scalars(
        select(Bin).options(joinedload(Bin.latest_telemetry))
    ).all()

    physical_bins = [b for b in bins if b.is_physical]
    online_count = 0
    offline_count = 0
    valid_fills: list[float] = []
    above_threshold = 0

    for b in physical_bins:
        status = compute_bin_status(b.last_seen_at, offline_timeout_seconds, now=now)
        if status == "online":
            online_count += 1
        else:
            offline_count += 1

        if b.latest_telemetry is not None and b.latest_telemetry.fill_percent is not None:
            fill = b.latest_telemetry.fill_percent
            valid_fills.append(fill)
            if fill >= fill_threshold_percent:
                above_threshold += 1

    total_records = session.scalar(select(func.count(Telemetry.id))) or 0
    avg_fill = (
        round(sum(valid_fills) / len(valid_fills), 2) if valid_fills else None
    )

    return OverviewStatsResponse(
        total_physical_bins=len(physical_bins),
        online_bins=online_count,
        offline_bins=offline_count,
        average_fill_percent=avg_fill,
        fill_threshold_percent=fill_threshold_percent,
        bins_above_fill_threshold=above_threshold,
        total_telemetry_records=int(total_records),
    )
