"""Risk classification, collection priority, calibration, and ML status endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.config import Settings, get_settings, load_risk_config
from app.database import get_db
from app.models import Alert, Bin, BinCalibration
from app.schemas import (
    BinCalibrationOut,
    CollectionPrioritiesResponse,
    MLStatusResponse,
    PriorityScoreOut,
    RiskAssessmentOut,
    RiskStatsResponse,
)
from app.services.alert_service import sync_offline_alerts
from app.services.bin_service import compute_bin_status
from app.services.calibration import get_bin_calibration
from app.services.priority_engine import evaluate_bin_priority, rank_collection_priorities
from app.services.risk_engine import evaluate_bin_risk
from ml.predict import get_ml_status, predict_supplementary_risk

router = APIRouter(prefix="/api", tags=["intelligence"])


@router.get("/bins/{bin_id}/risk", response_model=RiskAssessmentOut)
def get_bin_risk(
    bin_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RiskAssessmentOut:
    """Return deterministic threshold-based decomposition risk for a bin."""
    b = db.scalar(
        select(Bin).options(joinedload(Bin.latest_telemetry)).where(Bin.bin_id == bin_id)
    )
    if b is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bin '{bin_id}' not found",
        )

    risk_cfg = load_risk_config(settings.risk_config_path)
    cal = get_bin_calibration(db, bin_id)
    bin_status = compute_bin_status(b.last_seen_at, settings.bin_offline_timeout_seconds)
    risk = evaluate_bin_risk(
        b,
        b.latest_telemetry,
        cal,
        risk_cfg,
        is_stale=(bin_status == "offline"),
    )

    if b.latest_telemetry is not None:
        ml_pred, ml_model = predict_supplementary_risk(
            gas_relative_percent=risk.gas_relative_percent,
            temperature_c=b.latest_telemetry.temperature_c,
            humidity=b.latest_telemetry.humidity,
            models_dir=settings.ml_models_dir,
        )
        risk.ml_prediction = ml_pred
        risk.ml_model_type = ml_model

    return risk


@router.get("/bins/{bin_id}/priority", response_model=PriorityScoreOut)
def get_bin_priority(
    bin_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PriorityScoreOut:
    """Return weighted collection priority score for a bin."""
    b = db.scalar(
        select(Bin).options(joinedload(Bin.latest_telemetry)).where(Bin.bin_id == bin_id)
    )
    if b is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bin '{bin_id}' not found",
        )

    risk_cfg = load_risk_config(settings.risk_config_path)
    cal = get_bin_calibration(db, bin_id)
    bin_status = compute_bin_status(b.last_seen_at, settings.bin_offline_timeout_seconds)
    return evaluate_bin_priority(
        b,
        b.latest_telemetry,
        cal,
        risk_cfg,
        is_offline=(bin_status == "offline"),
    )


@router.get("/bins/{bin_id}/calibration", response_model=BinCalibrationOut | None)
def get_calibration(
    bin_id: str,
    db: Session = Depends(get_db),
) -> BinCalibrationOut | None:
    """Return current per-bin sensor calibration configuration if present."""
    exists = db.scalar(select(Bin.id).where(Bin.bin_id == bin_id))
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bin '{bin_id}' not found",
        )
    cal = get_bin_calibration(db, bin_id)
    return BinCalibrationOut.model_validate(cal) if cal is not None else None


@router.get("/collection/priorities", response_model=CollectionPrioritiesResponse)
def get_collection_priorities(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CollectionPrioritiesResponse:
    """Rank physical bins by descending collection priority score."""
    now = datetime.now(timezone.utc)
    risk_cfg = load_risk_config(settings.risk_config_path)
    calibrations = {
        c.bin_id: c for c in db.scalars(select(BinCalibration)).all()
    }
    physical_bins = db.scalars(
        select(Bin)
        .options(joinedload(Bin.latest_telemetry))
        .where(Bin.is_physical.is_(True))
        .order_by(Bin.bin_id.asc())
    ).all()

    items: list[PriorityScoreOut] = []
    for b in physical_bins:
        bin_status = compute_bin_status(
            b.last_seen_at, settings.bin_offline_timeout_seconds, now=now
        )
        items.append(
            evaluate_bin_priority(
                b,
                b.latest_telemetry,
                calibrations.get(b.bin_id),
                risk_cfg,
                is_offline=(bin_status == "offline"),
                now=now,
            )
        )

    return rank_collection_priorities(items, evaluated_at=now)


@router.get("/stats/risk", response_model=RiskStatsResponse)
def get_risk_stats(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RiskStatsResponse:
    """Return risk distribution counts across registered physical bins."""
    now = datetime.now(timezone.utc)
    sync_offline_alerts(db, settings.bin_offline_timeout_seconds, now=now)
    risk_cfg = load_risk_config(settings.risk_config_path)
    calibrations = {
        c.bin_id: c for c in db.scalars(select(BinCalibration)).all()
    }
    physical_bins = db.scalars(
        select(Bin)
        .options(joinedload(Bin.latest_telemetry))
        .where(Bin.is_physical.is_(True))
    ).all()

    counts = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "UNKNOWN": 0}
    online_count = 0
    offline_count = 0
    for b in physical_bins:
        bin_status = compute_bin_status(
            b.last_seen_at, settings.bin_offline_timeout_seconds, now=now
        )
        if bin_status == "offline":
            offline_count += 1
            continue
        online_count += 1
        r = evaluate_bin_risk(
            b,
            b.latest_telemetry,
            calibrations.get(b.bin_id),
            risk_cfg,
            is_stale=False,
            now=now,
        )
        counts[r.risk_level] += 1

    active_alerts = (
        db.scalar(select(func.count(Alert.id)).where(Alert.status == "active")) or 0
    )

    return RiskStatsResponse(
        total_physical_bins=len(physical_bins),
        online_bins=online_count,
        offline_bins=offline_count,
        low_risk_bins=counts["LOW"],
        medium_risk_bins=counts["MEDIUM"],
        high_risk_bins=counts["HIGH"],
        unknown_risk_bins=counts["UNKNOWN"],
        active_alerts_count=int(active_alerts),
        config_version=risk_cfg.version,
    )


@router.get("/ml/status", response_model=MLStatusResponse)
def ml_status(settings: Settings = Depends(get_settings)) -> MLStatusResponse:
    """Return availability and evaluation metadata for supplementary ML models."""
    return get_ml_status(
        models_dir=settings.ml_models_dir,
        reports_dir=settings.ml_reports_dir,
    )
